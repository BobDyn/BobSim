const assert=require('node:assert/strict');
const element=()=>({innerHTML:'',className:'',classList:{add(){}},setAttribute(){},addEventListener(){},
  contains(){return false;},append(){},remove(){},getScreenCTM(){return {inverse(){return {};}};},
  createSVGPoint(){return {x:0,y:0,matrixTransform(){return this;}};}});
global.document={activeElement:null,createElement:element,createElementNS:element};
require('../app/static/ui/plot_camera.js');
require('../app/static/ui/envelope_plot.js');
let chosen;
const plot=new BobSimEnvelopePlot.Plot(element(),p=>{chosen=p;});
const p=(id,x,y,speed)=>({id,x,y,speed,color:'blue',label:id});
const low=p('low',0,0,10),high=p('high',0,0,20);
const options={mode:'3d',points:[low,high],curves:[{points:[low],color:'blue'},{points:[high],color:'blue'}],
  xRange:[-1,1],yRange:[-1,1],xLabel:'Lateral acceleration',yLabel:'Response',legend:[]};
plot.draw(options);
assert.equal(plot.positions.get('low')[0],plot.positions.get('high')[0]);
assert(plot.positions.get('high')[1]<plot.positions.get('low')[1]); // Speed increases vertically.
assert.equal((plot.svg.innerHTML.match(/<path /g)||[]).length,2); // No invented connection across a gap.
const before=plot.svg.innerHTML;plot.yaw+=.8;plot.draw(options);assert.notEqual(plot.svg.innerHTML,before);
plot.reset();assert.equal(plot.svg.innerHTML,before);
const many=Array.from({length:3600},(_,i)=>p(String(i),i/3600,0,10));
plot.draw({...options,mode:'2d',points:many,curves:[{points:many,color:'blue'}]});
assert.equal(plot.positions.size,3600); // Decorative marker capping must not discard samples.
assert((plot.svg.innerHTML.match(/<circle /g)||[]).length<1000);
const coordinate=plot.positions.get('1001');
assert.equal(plot.nearest({clientX:coordinate[0],clientY:coordinate[1]}),'1001');
plot.pick('1001');assert.equal(chosen,many[1001]);
plot.draw({...plot.options,selected:'1001'});
assert.match(plot.svg.innerHTML,/data-point="1001"[^>]+aria-pressed="true"/);
plot.dispose();
console.log('Shared envelope preserves gaps, vertical velocity, exact samples, selection and reset.');

require('../app/static/ui/envelope_surface.js');
const boundary=(speed,index,count=3,vehicle='Baseline',samples=5)=>['accel','brake'].map(branch=>({
  vehicle,color:'blue',envelope:{branch,slice:index,slices:count,samples,complete:true},
  points:Array.from({length:samples},(_,i)=>{
    const x=2*i/(samples-1)-1,y=(branch==='accel'?1:-1)*(1-x*x);
    return p(`${vehicle}/${speed}/${branch}/${i}`,x,y,speed);
  })
}));
const curves=[...boundary(10,0),...boundary(20,1,3,'Baseline',7),...boundary(30,2)];
const faces=BobSimEnvelopeSurface.build(curves);
assert(faces.length>0);
// Every mesh edge belongs to exactly two triangles: unequal sampling still
// yields a closed shell, including both end caps, without synthetic samples.
const edges=new Map();
for(const face of faces)for(let i=0;i<3;i++) {
 const key=[face.points[i].id,face.points[(i+1)%3].id].sort().join('|');
 edges.set(key,(edges.get(key)||0)+1);
}
assert([...edges.values()].every(n=>n===2));
const recorded=new Set(curves.flatMap(c=>c.points));
assert(faces.every(f=>f.points.every(p=>recorded.has(p))));
const rejected=structuredClone(curves);rejected[2].envelope.complete=false;
assert(BobSimEnvelopeSurface.build(rejected).every(f=>new Set(f.points.map(p=>p.speed)).size===1));
const missing=curves.filter(c=>c.points[0].speed!==20);
assert(BobSimEnvelopeSurface.build(missing).every(f=>new Set(f.points.map(p=>p.speed)).size===1));
const open=structuredClone(curves);for(const c of open)if(c.envelope.branch==='accel')c.points[0].y+=1;
assert.equal(BobSimEnvelopeSurface.build(open).length,0);
const crossing=structuredClone(curves);for(const c of crossing)if(c.envelope.branch==='accel')c.points[2].y=-2;
assert.equal(BobSimEnvelopeSurface.build(crossing).length,0);
const compared=[...curves,...boundary(10,0,3,'Variant'),...boundary(20,1,3,'Variant'),...boundary(30,2,3,'Variant')];
assert(BobSimEnvelopeSurface.build(compared).every(f=>new Set(f.points.map(p=>p.id.split('/')[0])).size===1));
const all=curves.flatMap(c=>c.points);
plot.draw({...options,points:all,curves,faces,showAllPoints:true});
assert.equal((plot.svg.innerHTML.match(/<circle /g)||[]).length,all.length);
assert.equal([...plot.svg.innerHTML.matchAll(/data-surface="(\d+)"/g)].reduce((n,m)=>n+Number(m[1]),0),faces.length);
plot.draw({...plot.options,mode:'2d'});assert(!plot.svg.innerHTML.includes('data-surface='));
console.log('GGV mesh is closed, preserves all samples, separates vehicles and leaves incomplete slices open.');
