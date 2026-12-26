// Load the shipped GLB with the shipped, offline decoder. No GPU or npm install needed.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {Vector3, Quaternion} from "./static/three-loader.min.mjs";
import {loadRobot} from "./cad.mjs";

const {model, poses, names} = JSON.parse(readFileSync(0,"utf8"));
const bytes = readFileSync(new URL("./static/robot.glb", import.meta.url));
const rig = await loadRobot(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset+bytes.length), model);
const {root} = rig;
const pos = node => node.getWorldPosition(new Vector3());
const axis = node => new Vector3(...node.userData.axis).applyQuaternion(node.getWorldQuaternion(new Quaternion()));
const near = (a,b,eps=3e-6) => assert.ok(Math.abs(a-b)<eps, a+" != "+b);
const find = name => {
  const node = root.getObjectByName(name);
  assert.ok(node, "missing "+name);
  return node;
};
for (const name of names) find(name);
let meshes = 0, faces = 0;
root.traverse(node=>{
  if(!node.isMesh)return;
  meshes++;
  assert.ok(node.geometry.attributes.color && node.geometry.attributes.normal);
  faces+=node.geometry.index.count/3;
});
assert.equal(meshes,29);
assert.ok(faces > 100000 && faces < 400000);
assert.deepEqual(rig.modules.map(m=>m.id),[2,1,3]);
const wheels = model.modules.map(({azimuth},i)=>({angle:azimuth+i*.8,spin:1.42*(i+1)}));
const surfaces = rig.modules.map(({steer}) => {
  const items = [];
  steer.node.traverse(node=>{if(node.isMesh)items.push([node,node.material]);});
  assert.ok(items.length>0);
  return items;
});
rig.update(wheels.map((w,i)=>({...w,valid:i!==1})),null,false);
for (const [i,items] of surfaces.entries()) {
  for (const [mesh,material] of items) assert.equal(mesh.material===material,i!==1);
}
rig.update(wheels,null,false);
for(const [mesh,material] of surfaces[1])assert.equal(mesh.material,material);
const landmarks={pivot:"link",carriage:"z_link",slider:"r_link",cup:"vortex_catcher_mount",jaw:"gripper_link"};
for(const {upper,expected} of poses) {
  rig.update(wheels,upper,false,[.12,.23,.34]);
  root.updateMatrixWorld(true);
  assert.equal(find("link").visible,true);
  for(const [key,name] of Object.entries(landmarks)) {
    pos(find(name)).toArray().forEach((v,i)=>near(v,expected[key][i]));
  }
  for(const [i,{steer,wheel}] of rig.modules.entries()) {
    const p=pos(steer.node),v=axis(wheel.node);
    near(Math.hypot(p.x,p.y),.2699715);
    near(v.y,Math.cos(wheels[i].angle));
    near(-v.x,Math.sin(wheels[i].angle));
    near(v.z,0);
  }
  for(const name of ["oddom_wheel_link_2","oddom_wheel_link_3","oddom_wheel_limk_1"]) {
    near(pos(find(name)).z,model.roller_radius);
  }
}
rig.update(wheels,null,false);
assert.equal(find("link").visible,false,"stale arm must disappear");
rig.update(wheels,null,true);
assert.equal(find("link").visible,true,"explicit CAD reference");
rig.update(wheels,null,false);
assert.equal(find("link").visible,false);
