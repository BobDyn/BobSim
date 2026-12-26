/* Portable Simulation and Study documents. Import never overwrites an existing workspace. */
(() => {
  const picker = document.createElement('input');
  picker.type='file'; picker.accept='.bobsim'; picker.hidden=true;
  document.body.appendChild(picker);
  const message = text => {
    document.getElementById(state.view==='study' ? 'study-message' : 'simulation-workspace-status').textContent=text;
  };
  async function perform(label, action) {
    const done=window.BobSimActivity.begin(label);message(label);
    try {await action();message('');} catch(error) {message(error.message);} finally {done();}
  }
  async function exportDocument(kind) {
    if(kind==='study'&&!window.BobSimStudies.safeToLeave())return;
    if(state.dirtyVehicle) {message('Save your vehicle changes before exporting.');return;}
    await saveSimulationEdits();
    const id=kind==='study'?window.BobSimStudies.identity():undefined;
    if(kind==='study'&&!id)throw Error('Create or open a study first.');
    const result=await api('/api/packages/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,id})});
    const link=document.createElement('a');link.href='/files/'+encodeURIComponent(result.path);link.download=result.filename;link.click();
  }
  for(const kind of ['simulation','study']) {
    document.getElementById('export-'+kind+'-package').onclick=()=>perform('Packaging '+kind+' and its attachments…',()=>exportDocument(kind));
    document.getElementById('import-'+kind+'-package').onclick=()=>{
      if(!window.BobSimStudies.safeToLeave())return;
      if(state.dirtyVehicle) {message('Save your vehicle changes before importing.');return;}
      picker.value='';picker.click();
    };
  }
  picker.onchange=()=>{
    const file=picker.files[0];if(!file)return;
    perform('Importing package…',async()=>{
      await saveSimulationEdits();
      // The manifest determines the document type, even when opened from the other section.
      const result=await api('/api/packages/import',{method:'POST',headers:{'Content-Type':'application/zip'},body:file});
      if(result.kind==='study') {
        await window.BobSimStudies.imported(result.id);
        setView('study');
      } else {
        await loadVehicleSourceById(result.source_id);
        state.selectedSimulationId=null;state.selectedResultId=null;state.selectedVisualizationId=null;
        await savedSimulationWorkspace();
        if(result.study_id) {await window.BobSimStudies.imported(result.study_id);setView('study');}
        else setView('standard');
      }
    });
  };
})();
