// Only compressed position, index and UV streams arrive on stdin. No paths, URIs or images.
import {readFileSync} from 'node:fs'
import {MeshoptDecoder} from './vendor/meshoptimizer/decoder.mjs'
const raw=readFileSync(0)
const end=raw.indexOf(10)
const table=JSON.parse(raw.subarray(0,end).toString('utf8'))
let offset=end+1
for(const [n,stride,mode,filter,size] of table) {
  const data=raw.subarray(offset,offset+size)
  const dest=new Uint8Array(n*stride)
  MeshoptDecoder.decodeGltfBuffer(dest,n,stride,new Uint8Array(data),mode,filter)
  process.stdout.write(dest)
  offset+=size
}
