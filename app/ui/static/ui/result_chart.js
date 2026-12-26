/* Pure result renderer. The controller supplies resolved data and Plotly. */
(function(root) {
  'use strict';
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number=value=>Number.isFinite(value)?Number(value.toPrecision(7)).toLocaleString(undefined,{maximumSignificantDigits:7}):'—';
  const cell=value=>'"'+String(typeof value==='string'&&/^[\s]*[=+@-]/.test(value)?"'"+value:value??'').replaceAll('"','""')+'"';
  function csv(data) {
    const rows=[['Panel','Curve','X label','X','Y label','Y','Velocity (m/s)','Source']];
    for(const panel of data.panels)for(const t of panel.traces)for(let i=0;i<t.x.length;i++)
      rows.push([panel.title,t.label,panel.x_label,t.x[i],panel.y_label,t.y[i],t.speed_mps,t.fit?'Linear fit':'Recorded']);
    return rows.map(row=>row.map(cell).join(',')).join('\r\n');
  }
  function download(text,name,type='text/csv;charset=utf-8') {
    const url=URL.createObjectURL(new Blob([text],{type}));
    const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function envelopeData(panel,color) {
    const points=[],curves=[],groups=new Map();
    const vehicles=new Set(panel.traces.map(t=>t.vehicle_label).filter(Boolean));
    panel.traces.forEach((trace,ti)=>{
      const curvePoints=trace.x.map((x,i)=>({id:`${ti}/${i}`,x,y:trace.y[i],speed:trace.speed_mps,
        trace:ti,sample:i,color:color(trace.color,ti),endpoint:i===0||i===trace.x.length-1,
        label:`${trace.label} · ${panel.x_label}: ${number(x)} · ${panel.y_label}: ${number(trace.y[i])}`}));
      points.push(...curvePoints);curves.push({points:curvePoints,color:color(trace.color,ti),dash:trace.dash==='--',
        envelope:trace.envelope,vehicle:trace.vehicle_label,fit:trace.fit});
      const group=`${trace.vehicle_label||''}/${trace.speed_mps}`;
      groups.set(group,{label:`${vehicles.size>1?(trace.vehicle_label+' · '):''}${Number(trace.speed_mps.toPrecision(4))} m/s`,color:color(trace.color,ti)});
    });
    return {points,curves,faces:BobSimEnvelopeSurface.build(curves),showAllPoints:true,
      legend:[...groups.values()],xLabel:panel.x_label,yLabel:panel.y_label,
      xRange:panel.xlim||BobSimEnvelopePlot.extent(points,'x'),yRange:panel.ylim||BobSimEnvelopePlot.extent(points,'y')};
  }
  // Plotly receives plain text. Convert math spans from the shared PDF layout.
  function plotLabel(text) {
    const symbols={delta:'δ',kappa:'κ',phi:'φ',alpha:'α',beta:'β',theta:'θ',omega:'ω',mu:'μ',psi:'ψ',
      gamma:'γ',Delta:'Δ',rho:'ρ',circ:'°',cdot:'·',times:'×'};
    return String(text ?? '').replace(/\$([^\$]+)\$/g, (_,math)=>math
      .replace(/\\(?:mathrm|text|operatorname)\{([^{}]*)\}/g,'$1')
      .replace(/\\([a-zA-Z]+)/g,(_,name)=>symbols[name] || name)
      .replace(/\^\{?2\}?/g,'²').replace(/\^\{?3\}?/g,'³').replace(/\^°/g,'°')
      .replace(/[{}]/g,'').replace(/\\[, ]/g,' '));
  }
  function mount(host,data,Plotly,options={}) {
    data={...data,panels:data.panels.map(panel=>({...panel,title:plotLabel(panel.title),
      x_label:plotLabel(panel.x_label),y_label:plotLabel(panel.y_label),
      traces:panel.traces.map(trace=>({...trace,label:plotLabel(trace.label)}))}))};
    let mode=options.mode||(data.spatial&&data.title==='GGV envelope'?'3d':'2d'),disposed=false;
    const charts=[], observers=[], resizeHandlers=[];
    const theme=getComputedStyle(host);
    const variable=(key,fallback)=>theme.getPropertyValue(key).trim()||fallback;
    const ink=variable('--ink','#243441'),line=variable('--line','#ccd3da'),paper=variable('--surface','#ffffff');
    const palette=Array.from({length:10},(_,i)=>variable('--plot-series-'+(i%6),['#1f77b4','#ff7f0e','#2ca02c'][i%3]));
    const color=(value,index)=>/^C\d+$/.test(value||'')?palette[Number(value.slice(1))%palette.length]:
      ['black','white','#000000','#ffffff'].includes(value)?ink:value||palette[index%palette.length];
    host.innerHTML=`<div class="result-chart-toolbar">${data.spatial?'<div role="group" aria-label="Plot dimensions"><button type="button" data-mode="2d">2D</button><button type="button" data-mode="3d">3D</button></div>':''}<button type="button" data-reset>Reset view</button><details class="result-chart-actions"><summary>Plot options</summary><div><button type="button" data-expand>Expand plot</button><button type="button" data-csv>Plot CSV</button></div></details></div><div class="result-chart-panels"></div>`;
    host.classList.add('result-chart-host');host.classList.toggle('result-envelope-host',data.spatial);
    const expand=host.querySelector('[data-expand]');
    expand.hidden=!host.requestFullscreen;
    expand.onclick=async()=>{try{if(document.fullscreenElement===host)await document.exitFullscreen();else await host.requestFullscreen();}catch(error){expand.title=error.message;}};
    const fullScreenChanged=()=>{expand.textContent=document.fullscreenElement===host?'Exit expanded view':'Expand plot';};
    document.addEventListener('fullscreenchange',fullScreenChanged);
    const container=host.querySelector('.result-chart-panels');
    container.classList.toggle('multiple',data.panels.length>1);
    data.panels.forEach(panel=>{
      const section=document.createElement('section');section.className='result-chart-panel';
      section.innerHTML=`${data.spatial?'':`<h3>${esc(panel.title)}</h3>`}<div class="result-chart-canvas" aria-label="${esc(panel.title)}"></div><details class="result-chart-inspection"><summary>Point values</summary><div class="result-chart-toolbar"><label>Curve<select data-curve>${panel.traces.map((t,i)=>`<option value="${i}">${esc(t.label)}${t.fit?'':' · '+t.x.length+' samples'}</option>`).join('')}</select></label><label>Sample<input data-sample type="number" min="1" step="1" value="1"></label></div><output aria-live="polite"></output></details>`;
      container.append(section);
      const chart=section.querySelector('.result-chart-canvas'), curve=section.querySelector('[data-curve]'),sample=section.querySelector('[data-sample]');
      let envelope,selected;
      const envelopeModel=data.spatial?envelopeData(panel,color):null;
      const envelopeState=()=>({...envelopeModel,mode,selected,radius:1.6});
      function inspect(ti,pi) {
        const t=panel.traces[ti];if(!t)return;
        pi=Math.max(0,Math.min(t.x.length-1,pi));selected=`${ti}/${pi}`;curve.value=ti;sample.value=pi+1;sample.max=t.x.length;
        section.querySelector('output').textContent=`${panel.x_label}: ${number(t.x[pi])} · ${panel.y_label}: ${number(t.y[pi])}${Number.isFinite(t.speed_mps)?' · Velocity: '+number(t.speed_mps)+' m/s':''}${t.fit?' · Linear fit':''}`;
        if(envelope)envelope.draw(envelopeState());
      }
      if(data.spatial){envelope=new BobSimEnvelopePlot.Plot(chart,p=>{inspect(p.trace,p.sample);section.querySelector('details').open=true;});}
      curve.onchange=()=>inspect(Number(curve.value),0);sample.onchange=()=>inspect(Number(curve.value),Math.trunc(Number(sample.value)||1)-1);inspect(0,0);
      charts.push({chart,panel,inspect,section,envelope,envelopeState});
      const resize=()=>{
        if(!envelope&&chart.isConnected&&chart.clientWidth){
          BobSimResultPlot.fitHeight(chart);
          if(chart.data)Plotly.Plots.resize(chart);
        }
      };
      const observer=new ResizeObserver(resize);
      root.addEventListener('resize',resize);resizeHandlers.push(resize);
      observer.observe(chart);observers.push(observer);
    });
    async function draw() {
      host.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
      options.onMode?.(mode);
      await Promise.all(charts.map(async({chart,panel,inspect,section,envelope,envelopeState})=>{
        if(envelope){envelope.draw(envelopeState());return;}
        BobSimResultPlot.fitHeight(chart);
        const labels=new Set();
        const traces=panel.traces.map((t,i)=>{
          const showlegend=!labels.has(t.label);labels.add(t.label);
          const trace={type:'scatter',name:esc(t.label),legendgroup:t.label,showlegend,
            x:t.x,y:t.y,
            mode:t.lines?(t.markers?'lines+markers':'lines'):'markers',connectgaps:false,
            opacity:t.opacity??1,line:{color:color(t.color,i),width:t.width??2,dash:({'--':'dash',':':'dot','-.':'dashdot'})[t.dash]||'solid'},
            marker:{color:color(t.color,i),size:3},
            hovertemplate:esc(panel.x_label)+': %{x:.6g}<br>'+esc(panel.y_label)+': %{y:.6g}'+
              (Number.isFinite(t.speed_mps)?'<br>Velocity: '+number(t.speed_mps)+' m/s':'')+'<extra>%{fullData.name}</extra>'};
          return trace;
        });
        const axis=(label,scale,range)=>({title:{text:esc(label),standoff:12},type:scale==='log'?'log':'linear',
          ...(range?{range:scale==='log'?range.map(Math.log10):range}:{}),showgrid:panel.grid!==false,gridcolor:line,zerolinecolor:line,automargin:true});
        const refs=Array.isArray(panel.references)?panel.references:[panel.references];
        const layout={autosize:true,paper_bgcolor:paper,plot_bgcolor:paper,font:{color:ink,size:12},
          margin:{l:65,r:20,t:16,b:80},hovermode:'closest',showlegend:panel.legend!==false,
          hoverlabel:{bgcolor:paper,bordercolor:line,font:{color:ink},namelength:-1},
          legend:{orientation:'h',y:-.22,x:0,font:{size:11},maxheight:.2},
          xaxis:axis(panel.x_label,panel.xscale,panel.xlim),yaxis:axis(panel.y_label,panel.yscale,panel.ylim),
          annotations:refs.filter(r=>r.type==='horizontal'&&r.label).map(r=>({xref:'paper',x:1,y:r.y,text:esc(r.label),showarrow:false,yanchor:'bottom',xanchor:'right'})),
          shapes:refs.filter(r=>r.type==='horizontal').map(r=>({type:'line',xref:'paper',x0:0,x1:1,y0:r.y,y1:r.y,line:{color:ink,dash:'dot'}}))};
        if(panel.aspect==='equal')Object.assign(layout.yaxis,{scaleanchor:'x',scaleratio:1});
        if(disposed)return;
        await Plotly.react(chart,traces,layout,{displaylogo:false,responsive:false,scrollZoom:false,
          modeBarButtonsToRemove:['select2d','lasso2d'],toImageButtonOptions:{filename:'study-plot',format:'png',scale:2}});
        if(disposed){Plotly.purge(chart);return;}
        chart.removeAllListeners('plotly_click');
        chart.on('plotly_click',event=>{const p=event.points?.[0];if(p){inspect(p.curveNumber,p.pointNumber);section.querySelector('details').open=true;}});
      }));
    }
    host.querySelectorAll('[data-mode]').forEach(button=>button.onclick=()=>{mode=button.dataset.mode;draw();});
    host.querySelector('[data-reset]').onclick=()=>{if(data.spatial)charts.forEach(c=>c.envelope.reset());else draw();};
    host.querySelector('[data-csv]').onclick=()=>download(csv(data),'study-plot.csv');
    const ready=draw();
    return {ready,dispose(){disposed=true;document.removeEventListener('fullscreenchange',fullScreenChanged);resizeHandlers.forEach(r=>root.removeEventListener('resize',r));observers.forEach(o=>o.disconnect());charts.forEach(({chart,envelope})=>envelope?envelope.dispose():Plotly.purge(chart));}};
  }
  root.BobSimResultChart={mount,csv,download};
})(globalThis);
