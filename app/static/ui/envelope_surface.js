/* Triangulate complete paired boundaries; never infer closure across missing data. */
(function(root) {
  'use strict';
  function slice(curves) {
    const upper=curves.filter(c=>c.envelope?.branch==='accel'),lower=curves.filter(c=>c.envelope?.branch==='brake');
    if(upper.length!==1||lower.length!==1)return null;
    const a=upper[0],b=lower[0],meta=a.envelope;
    if(![a,b].every(c=>c.envelope.complete&&c.points.length===c.envelope.samples&&c.points.length>=3))return null;
    if(meta.slice!==b.envelope.slice||meta.slices!==b.envelope.slices||a.points.length!==b.points.length)return null;
    let top=a.points.slice(),bottom=b.points.slice();
    if(top[0].x>top.at(-1).x){top.reverse();bottom.reverse();}
    const tolerance=1e-8*Math.max(1,...top.concat(bottom).flatMap(p=>[Math.abs(p.x),Math.abs(p.y)]));
    const same=(p,q)=>Math.hypot(p.x-q.x,p.y-q.y)<=tolerance;
    if(!same(top[0],bottom[0])||!same(top.at(-1),bottom.at(-1)))return null;
    // The paired, monotonic lateral grid defines an unambiguous simple polygon.
    if(top.some((p,i)=>Math.abs(p.x-bottom[i].x)>tolerance||(i&&p.x<=top[i-1].x)))return null;
    const differences=top.map((p,i)=>p.y-bottom[i].y);
    if(differences.some(d=>d>tolerance)&&differences.some(d=>d<-tolerance))return null;
    if(!differences.some(d=>Math.abs(d)>tolerance))return null;
    bottom[0]=top[0];bottom[bottom.length-1]=top.at(-1);
    const ring=top.concat(bottom.slice(1,-1).reverse());
    const distances=[0];
    for(let i=0;i<ring.length;i++) {
      const p=ring[i],q=ring[(i+1)%ring.length];
      distances.push(distances.at(-1)+Math.hypot(p.x-q.x,p.y-q.y));
    }
    return {top,bottom,ring,progress:distances.map(d=>d/distances.at(-1)),meta,color:a.color,speed:top[0].speed};
  }
  function build(curves) {
    const vehicles=new Map(),faces=[];
    for(const curve of curves) {
      if(!curve.envelope||curve.fit)continue;
      const key=curve.vehicle||'',slices=vehicles.get(key)||new Map();
      const speed=curve.points[0]?.speed;
      slices.set(speed,[...(slices.get(speed)||[]),curve]);vehicles.set(key,slices);
    }
    const triangle=(points,color)=>{
      if(new Set(points.map(p=>p.id)).size===3)faces.push({points,color});
    };
    const cap=s=>{
      for(let i=0;i<s.top.length-1;i++) {
        triangle([s.top[i],s.bottom[i],s.top[i+1]],s.color);
        triangle([s.top[i+1],s.bottom[i],s.bottom[i+1]],s.color);
      }
    };
    for(const slices of vehicles.values()) {
      const ordered=[...slices.entries()].sort((a,b)=>a[0]-b[0]).map(([,c])=>slice(c));
      for(let k=0;k<ordered.length;k++) {
        const a=ordered[k];if(!a)continue;
        // End caps close only the recorded velocity range, never an internal gap.
        if(a.meta.slice===0||a.meta.slice===a.meta.slices-1)cap(a);
        const b=ordered[k+1];if(!b||b.meta.slice!==a.meta.slice+1)continue;
        let i=0,j=0;
        while(i<a.ring.length||j<b.ring.length) {
          const p=a.ring[i%a.ring.length],q=b.ring[j%b.ring.length];
          if(j===b.ring.length||(i<a.ring.length&&a.progress[i+1]<=b.progress[j+1])) {
            triangle([p,a.ring[(i+1)%a.ring.length],q],a.color);i++;
          } else {
            triangle([p,b.ring[(j+1)%b.ring.length],q],a.color);j++;
          }
        }
      }
    }
    return faces;
  }
  root.BobSimEnvelopeSurface={build};
})(globalThis);
