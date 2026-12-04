importScripts('runtime/pyodide.js');
const ready=(async()=>{
 const py=await loadPyodide({indexURL:new URL('runtime/',location.href).href});
 await py.loadPackage('pydantic');
 py.unpackArchive(await (await fetch('engine.zip')).arrayBuffer(),'zip');
 py.runPython(`
import json
from clawback.agent_reader import read
from clawback.ingest import IngestedDoc,OcrLine
from clawback.audit import audit
from clawback.domain import Answers
docs=[]
def compare(raw):
    packet=json.loads(raw)
    if 'inputs' in packet:
        docs.clear()
        for index,source in enumerate(packet['inputs']):
            lines=[OcrLine(**{**line,'bbox':tuple(line['bbox'])}) for line in source['lines']]
            doc=IngestedDoc(str(index),source['name'],'pdf',source['pages'],lines=lines,mean_conf=sum(l.conf for l in lines)/max(1,len(lines)))
            docs.append(read(doc, source.get('form')))
    return audit(docs,Answers(**packet.get('answers',{}))).model_dump_json()
`);
 return py;
})();
onmessage=async({data})=>{try{const py=await ready;py.globals.set('packet',JSON.stringify(data));postMessage({report:JSON.parse(py.runPython('compare(packet)'))})}catch(e){postMessage({error:'These documents could not be compared. Try clearer, itemized copies.'})}};
