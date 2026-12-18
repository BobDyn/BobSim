/* Shared scientific-view convention: lateral right, response away, velocity up. */
(function(root) {
  const azimuth=-.35, elevation=.35;
  function camera() {
    const distance=2.7, c=Math.cos(elevation);
    return {eye:{x:-Math.sin(azimuth)*c*distance,y:-Math.cos(azimuth)*c*distance,z:Math.sin(elevation)*distance},
      up:{x:0,y:0,z:1},center:{x:0,y:0,z:0},projection:{type:'orthographic'}};
  }
  function project(x,y,z,yaw=azimuth,pitch=elevation) {
    const depth=x*Math.sin(yaw)+y*Math.cos(yaw);
    return [x*Math.cos(yaw)-y*Math.sin(yaw),
      z*Math.cos(pitch)+depth*Math.sin(pitch),
      -depth*Math.cos(pitch)+z*Math.sin(pitch)];
  }
  root.BobSimPlotCamera=Object.freeze({azimuth,elevation,camera,project});
})(globalThis);
