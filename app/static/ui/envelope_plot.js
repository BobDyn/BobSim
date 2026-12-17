/* Shared 2D/3D sampled envelope renderer. Speed is the vertical 3D axis. */
(function(root) {
  'use strict';
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const format=value=>Number(value.toPrecision(4));
  function extent(points,key) {
    const maximum=Math.max(...points.map(p=>Math.abs(p[key])),1e-6)*1.08;
    const unit=10**Math.floor(Math.log10(maximum));
    const bound=Math.ceil(maximum/unit)*unit;
    return [-bound,bound];
  }
  class Plot {
    constructor(container, choose) {
      this.container=container; this.choose=choose; this.yaw=BobSimPlotCamera.azimuth; this.elevation=BobSimPlotCamera.elevation; this.zoom=1;
      this.svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
      this.svg.setAttribute('viewBox','0 0 800 520');
      this.svg.setAttribute('role','group');
      this.svg.classList.add('envelope-plot');
      this.svg.setAttribute('aria-label','Envelope operating points');
      this.legend=document.createElement('div');this.legend.className='envelope-legend';
      container.append(this.legend,this.svg);
      this.resize=()=>{if(this.options&&this.svg.isConnected)this.draw(this.options);};
      if(typeof ResizeObserver!=='undefined'){
        this.observer=new ResizeObserver(this.resize);this.observer.observe(container);
        root.addEventListener('resize',this.resize);
      }
      this.svg.addEventListener('pointerdown',e=>{
        if(e.button!==0)return;
        this.drag={x:e.clientX,y:e.clientY,yaw:this.yaw,elevation:this.elevation,
          point:e.target.closest('[data-point]')?.dataset.point || this.nearest(e),moved:false};
        this.svg.setPointerCapture(e.pointerId);
      });
      this.svg.addEventListener('pointermove',e=>{
        if(!this.drag)return;
        const dx=e.clientX-this.drag.x, dy=e.clientY-this.drag.y;
        if(Math.hypot(dx,dy)>5)this.drag.moved=true;
        if(this.options.mode==='3d' && this.drag.moved) {
          this.yaw=this.drag.yaw+dx*.008;
          this.elevation=Math.max(-1.2,Math.min(1.2,this.drag.elevation+dy*.006)); this.draw(this.options);
        }
      });
      this.svg.addEventListener('pointerup',e=>{
        const drag=this.drag; this.drag=null;
        if(this.svg.hasPointerCapture(e.pointerId))this.svg.releasePointerCapture(e.pointerId);
        if(drag?.point&&!drag.moved)this.pick(drag.point);
      });
      this.svg.addEventListener('pointercancel',()=>{this.drag=null;});
      this.svg.addEventListener('lostpointercapture',()=>{this.drag=null;});
      this.svg.addEventListener('keydown',e=>{
        const key=e.target.closest('[data-point]')?.dataset.point;
        if(key && ['Enter',' '].includes(e.key)){e.preventDefault();this.pick(key);}
        if(key && ['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(e.key)) {
          e.preventDefault();
          const nodes=[...this.svg.querySelectorAll('[data-point]')];
          const index=nodes.indexOf(e.target.closest('[data-point]'));
          const next=e.key==='Home'?0:e.key==='End'?nodes.length-1:
            Math.max(0,Math.min(nodes.length-1,index+(['ArrowLeft','ArrowUp'].includes(e.key)?-1:1)));
          nodes.forEach(node=>node.setAttribute('tabindex','-1'));
          nodes[next].setAttribute('tabindex','0');nodes[next].focus();
        }
      });
      this.svg.addEventListener('wheel',e=>{
        if(this.options.mode!=='3d')return;
        e.preventDefault();this.zoom=Math.max(.65,Math.min(1.8,this.zoom*Math.exp(-e.deltaY*.001)));this.draw(this.options);
      },{passive:false});
    }
    nearest(event) {
      const cursor=this.svg.createSVGPoint();cursor.x=event.clientX;cursor.y=event.clientY;
      const matrix=this.svg.getScreenCTM();if(!matrix)return null;
      const local=cursor.matrixTransform(matrix.inverse());let best=null,distance=100;
      for(const p of this.points||[]) {
        const q=this.positions?.get(p.id);if(!q)continue;
        const d=(q[0]-local.x)**2+(q[1]-local.y)**2;
        if(d<distance){distance=d;best=p.id;}
      }
      return best;
    }
    pick(key) {const p=this.points.find(p=>p.id===key);if(p)this.choose(p);}
    dispose() {this.observer?.disconnect();root.removeEventListener?.('resize',this.resize);this.svg.remove();this.legend.remove();}
    reset() {this.yaw=BobSimPlotCamera.azimuth;this.elevation=BobSimPlotCamera.elevation;this.zoom=1;this.draw(this.options);}
    draw(options) {
      const focused=this.svg.contains(document.activeElement) ? document.activeElement?.dataset.point : null;
      this.options=options;
      this.legend.innerHTML=(options.legend||[]).map(entry=>`<span><i style="background:${esc(entry.color)}"></i>${esc(entry.label)}</span>`).join('');
      root.BobSimResultPlot?.fitHeight(this.svg);
      const width=Math.max(300,this.svg.clientWidth||800),height=Math.max(220,this.svg.clientHeight||520);
      this.svg.setAttribute('viewBox',`0 0 ${width} ${height}`);
      const left=75,right=width-28,top=25,bottom=height-55;
      this.points=options.points;
      const points=this.points;
      if(!points.length){this.svg.innerHTML='<text x="400" y="250" text-anchor="middle" fill="var(--plot-text, #aebdcb)">Accepted operating points will appear here.</text>';return;}
      const xr=options.xRange,yr=options.yRange, speeds=[...new Set(points.map(p=>p.speed))].sort((a,b)=>a-b);
      const vr=[Math.min(...speeds),Math.max(...speeds)];
      const norm=(x,r)=>2*(x-r[0])/(r[1]-r[0]||1)-1;
      const project=(x,y,z)=>{
        const q=BobSimPlotCamera.project(x,y,z,this.yaw,this.elevation);
        const scale=Math.min((width-180)/3.4,(height-85)/3.2)*this.zoom;
        return [width/2+q[0]*scale,height/2-q[1]*scale,q[2]];
      };
      const position=p=>options.mode==='3d'?project(norm(p.x,xr),norm(p.y,yr),speeds.length===1?0:norm(p.speed,vr))
        :[left+(p.x-xr[0])/(xr[1]-xr[0])*(right-left),bottom-(p.y-yr[0])/(yr[1]-yr[0])*(bottom-top),0];
      this.positions=new Map(points.map(p=>[p.id,position(p)]));
      const line=(a,b,color,dash='',width=1)=>`<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="${color}" stroke-width="${width}" ${dash?'stroke-dasharray="'+dash+'"':''}/>`;
      const text=(x,y,t,anchor='middle')=>`<text x="${x}" y="${y}" text-anchor="${anchor}" fill="var(--plot-text, #b9c8d5)" font-size="12">${esc(t)}</text>`;
      let html='';
      if(options.mode==='2d') {
        for(let i=0;i<=4;i++) {
          const x=left+i*(right-left)/4,y=bottom-i*(bottom-top)/4;
          html+=line([x,top],[x,bottom],'var(--plot-grid, #33404c)')+line([left,y],[right,y],'var(--plot-grid, #33404c)');
          html+=text(x,bottom+22,(xr[0]+i*(xr[1]-xr[0])/4).toFixed(1));
          html+=text(left-10,y+4,format(yr[0]+i*(yr[1]-yr[0])/4),'end');
        }
        const zero=position({x:0,y:0});
        html+=line([left,zero[1]],[right,zero[1]],'var(--plot-axis, #8596a4)','4 4');
        html+=text((left+right)/2,height-9,options.xLabel);
        html+=`<text transform="translate(17 ${(top+bottom)/2}) rotate(-90)" text-anchor="middle" fill="var(--plot-text, #b9c8d5)" font-size="12">${esc(options.yLabel)}</text>`;
      } else {
        const base=project(-1,-1,-1);
        for(const [end,label] of [[[1.2,-1,-1],options.xLabel],[[-1,1.2,-1],options.yLabel],[[-1,-1,1.2],'Velocity (m/s)']]) {
          const q=project(...end),depthAxis=label===options.yLabel;
          html+=line(base,q,'var(--plot-axis, #9aabba)','',1.4);
          if(label===options.xLabel)html+=text(width-20,height-8,label,'end');
          else if(depthAxis)html+=text(20,height-8,label,'start');
          else html+=text(q[0],Math.max(18,q[1]-18),label);
        }
        for(let i=0;i<=4;i++) {
          const n=-1+i*.5;
          html+=line(project(n,-1,-1),project(n,1,-1),'var(--plot-grid, #33404c)');
          html+=line(project(-1,n,-1),project(1,n,-1),'var(--plot-grid, #33404c)');
          let q=project(n,-1,-1);if(i>0)html+=text(q[0],q[1]+17,(xr[0]+i*(xr[1]-xr[0])/4).toFixed(1));
          q=project(-1,n,-1);html+=text(q[0]-10,q[1]+16,format(yr[0]+i*(yr[1]-yr[0])/4),'end');
        }
        const stride=Math.max(1,Math.ceil(speeds.length/(height<340?5:9)));
        for(const [index,v] of speeds.entries()){
          if(index%stride && index!==speeds.length-1)continue;
          const q=project(-1,-1,speeds.length===1?0:norm(v,vr));html+=text(q[0]-10,q[1]+4,format(v),'end');
        }
      }

      if(options.mode==='3d'&&options.faces?.length) {
        // Batch faces into shallow depth bands to keep rotation responsive. The
        // translucent shell leaves every recorded boundary sample visible.
        const bands=new Map();
        for(const face of options.faces) {
          const vertices=face.points.map(p=>this.positions.get(p.id));
          const depth=vertices.reduce((sum,p)=>sum+p[2],0)/3;
          const band=Math.round(depth*24),key=`${band}/${face.color}`;
          const batch=bands.get(key)||{depth:band,color:face.color,paths:[],count:0};
          batch.paths.push(vertices.map((p,i)=>`${i?'L':'M'}${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(' ')+'Z');
          batch.count++;bands.set(key,batch);
        }
        for(const batch of [...bands.values()].sort((a,b)=>a.depth-b.depth))
          html+=`<path data-surface="${batch.count}" d="${batch.paths.join(' ')}" fill="${esc(batch.color)}" fill-opacity="0.2" stroke="none" pointer-events="none"/>`;
      }
      for(const curve of options.curves) {
        const d=curve.points.map((p,i)=>{const q=this.positions.get(p.id);return `${i?'L':'M'}${q[0].toFixed(2)},${q[1].toFixed(2)}`;}).join(' ');
        html+=`<path d="${d}" fill="none" stroke="${esc(curve.color)}" stroke-width="1.3" ${curve.dash?'stroke-dasharray="3 3"':''}/>`;
      }
      const selectedKey=options.selected;
      const tabbable=points.some(p=>p.id===focused)?focused:points.some(p=>p.id===selectedKey)?selectedKey:points[0].id;
      // Adapters can show every marker; otherwise dense grids retain every
      // sample in paths and hit testing while limiting decorative markers.
      const stride=options.showAllPoints?1:Math.max(1,Math.ceil(points.length/900));
      const visible=points.filter((p,i)=>i%stride===0||p.id===selectedKey||p.id===tabbable||p.endpoint);
      for(const p of visible.sort((a,b)=>this.positions.get(a.id)[2]-this.positions.get(b.id)[2])) {
        const q=this.positions.get(p.id),chosen=p.id===selectedKey;
        html+=`<circle data-point="${esc(p.id)}" cx="${q[0]}" cy="${q[1]}" r="${chosen?6:options.radius||3.5}" fill="${chosen?'var(--plot-selected, #fff)':esc(p.color)}" stroke="${chosen?'var(--plot-selected, #fff)':'var(--plot-edge, #13202c)'}" stroke-width="${chosen?2:options.showAllPoints?0:1}" role="button" tabindex="${p.id===tabbable?0:-1}" aria-label="${esc(p.label)}" aria-pressed="${chosen}"><title>${esc(p.label)}</title></circle>`;
      }
      this.svg.innerHTML=html;
      if(focused) this.svg.querySelector(`[data-point="${CSS.escape(focused)}"]`)?.focus({preventScroll:true});
    }
  }
  root.BobSimEnvelopePlot={Plot,extent};
})(globalThis);
