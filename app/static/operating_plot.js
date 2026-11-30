/* Sampled YMD curves; 3D adds velocity, with no inferred surface or missing-point fill. */
(function (root) {
  'use strict';
  const palette = ['#67b8ff', '#f5b96e', '#a999ff', '#6dd7b0', '#ef91ad', '#b3cc70'].map((color,i)=>`var(--plot-series-${i}, ${color})`);
  const identity = p => `${p.speed}/${p.beta_deg}/${p.steering_deg}`;
  function accepted(cells) {
    return Object.values(cells || {}).filter(p => p.accepted && Number.isFinite(p.ay)
      && Number.isFinite(p.yaw_moment_Nm) && Number.isFinite(p.speed));
  }
  function extent(points, key) {
    const maximum = Math.max(...points.map(p => Math.abs(p[key])), 1e-6) * 1.08;
    const unit = 10 ** Math.floor(Math.log10(maximum));
    const bound = Math.ceil(maximum / unit) * unit;
    return [-bound, bound];
  }
  function segments(points) {
    const result = [];
    for (const [key, other, step] of [['beta_deg','steering_deg',5],['steering_deg','beta_deg',1]]) {
      const groups = new Map();
      for (const p of points) {
        const id = `${p.speed}/${p[key]}`;
        if (!groups.has(id)) groups.set(id, []);
        groups.get(id).push(p);
      }
      for (const group of groups.values()) {
        group.sort((a,b) => a[other]-b[other]);
        for (let i=1; i<group.length; i++) {
          if (Math.abs(group[i][other]-group[i-1][other]-step)<1e-8)
            result.push({a:group[i-1], b:group[i], family:key});
        }
      }
    }
    return result;
  }
  class Plot {
    constructor(container,choose) {
      this.plot=new BobSimEnvelopePlot.Plot(container,p=>choose(p.record));
    }
    reset(){this.plot.reset();}
    draw(options) {
      const all=accepted(options.cells),speeds=[...new Set(all.map(p=>p.speed))].sort((a,b)=>a-b);
      const records=options.mode==='3d'?all:all.filter(p=>p.speed===options.speed);
      const points=records.map(p=>({id:identity(p),x:p.ay,y:p.yaw_moment_Nm,speed:p.speed,record:p,
        color:palette[speeds.indexOf(p.speed)%palette.length],
        label:`${p.speed} m/s, sideslip ${p.beta_deg}°, steering ${p.steering_deg}°; ay ${p.ay.toFixed(2)} m/s², moment ${p.yaw_moment_Nm.toFixed(1)} N·m`}));
      const index=new Map(points.map(p=>[p.id,p]));
      const curves=segments(records).map(s=>({points:[index.get(identity(s.a)),index.get(identity(s.b))],
        color:options.mode==='3d'?palette[speeds.indexOf(s.a.speed)%palette.length]:s.family==='beta_deg'?palette[0]:palette[1],dash:s.family!=='beta_deg'}));
      const legend=options.mode==='3d'?speeds.map((v,i)=>({label:`${v} m/s`,color:palette[i%palette.length]})):
        [{label:'Constant sideslip',color:palette[0]},{label:'Constant steering',color:palette[1]}];
      this.plot.draw({points,curves,mode:options.mode,xRange:extent(all,'ay'),yRange:extent(all,'yaw_moment_Nm'),
        xLabel:'Lateral acceleration (m/s²)',yLabel:'Yaw moment (N·m)',legend,
        selected:options.selected?`${options.selected.speed}/${options.selected.beta}/${options.selected.steering}`:null});
    }
  }
  root.BobSimOperatingPlot={Plot,accepted,segments,identity};
})(typeof window==='undefined'?globalThis:window);
