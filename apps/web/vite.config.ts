export default {cacheDir:"/tmp/tracely-vite",server:{proxy:{'/api':{target:'http://api:8000',rewrite:(p:string)=>p.slice(4)}}}}
