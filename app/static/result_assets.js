/* Offline plotting dependency, loaded only by the results controller on demand. */
(() => {
  let pending;
  window.loadResultCharts = () => {
    if(window.Plotly)return Promise.resolve(window.Plotly);
    if(!pending)pending=new Promise((resolve,reject)=>{
      const script=document.createElement('script');
      script.src='/static/vendor/plotly/plotly.min.js';
      script.onload=()=>resolve(window.Plotly);
      script.onerror=()=>{script.remove();pending=null;reject(new Error('Interactive plotting library could not be loaded.'));};
      document.head.append(script);
    });
    return pending;
  };
})();
