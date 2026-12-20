// Serve only the compiled site, including Vite's browser-history fallback.
// No packages, outbound requests or public listener are required.
import {createServer} from 'node:http'
import {readFile} from 'node:fs/promises'
import {extname} from 'node:path'

const types={'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css',
  '.jpg':'image/jpeg','.png':'image/png','.glb':'model/gltf-binary'}
const pages=['/','/simulation-lab','/simulation-lab/landfill','/simulation-lab/spatial']
const port=Number(process.argv[2]||5173)
const host='127.0.0.1'
const server=createServer(async(req,res)=>{
  const path=req.url.split('?')[0]
  const file=pages.includes(path)?'/index.html':path
  if(req.headers.host!==host+':'+port || req.method!=='GET' ||
     !/^\/(?:index\.html|(?:assets(?:\/vector-2\.3a|\/vector-2\.3c\.1)?|models|site)\/[A-Za-z0-9_-]+\.(?:js|css|png|jpg|glb))$/.test(file)){
    res.writeHead(404).end()
    return
  }
  try{
    const data=await readFile(new URL('./dist'+file,import.meta.url))
    res.writeHead(200,{'content-type':types[extname(file)],'content-length':data.length}).end(data)
  }catch{
    res.writeHead(404).end()
  }
})
server.listen(port,host,()=>console.log('Open http://'+host+':'+port+'/simulation-lab/landfill'))
