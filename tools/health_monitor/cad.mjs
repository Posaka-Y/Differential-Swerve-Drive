/* Offline WebGL renderer. Shared replay state and controls live in flight.js. */
import * as T from "./static/three-loader.min.mjs";

const pi = Math.PI;
const mint = 0x52e6c7;
const zAxis = new T.Vector3(0, 0, 1);

// Load the actual URDF tree stored in the GLB. The sole Y-up transform belongs
// to glTF. The second rotation maps the CAD -Y forward to REP-103 +X.
export async function loadRobot(buffer, model) {
  const loader = new T.GLTFLoader().setMeshoptDecoder(T.MeshoptDecoder);
  const {scene} = await loader.parseAsync(buffer, "");
  const root = new T.Group();
  scene.rotation.x = pi / 2;
  root.rotation.z = pi / 2;
  root.position.z = model.base_z;
  root.add(scene);
  root.updateMatrixWorld(true);

  const delta = new T.Quaternion();
  const joints = new Map();
  scene.traverse(node => {
    if (node.isMesh) {
      node.castShadow = node.receiveShadow = true;
      node.material.metalness = .4;
      node.material.roughness = .32;
    }
    if (!node.userData.axis) return;
    const axis = new T.Vector3(...node.userData.axis).normalize();
    const origin = node.position.clone(), rotation = node.quaternion.clone();
    const slide = axis.clone().applyQuaternion(rotation);
    const move = node.userData.motion === "prismatic"
      ? q => node.position.copy(origin).addScaledVector(slide, q)
      : q => node.quaternion.copy(rotation).multiply(delta.setFromAxisAngle(axis, q));
    joints.set(node.name, {
      node, move, pivot: node.getWorldPosition(new T.Vector3()),
      direction: axis.clone().applyQuaternion(node.getWorldQuaternion(new T.Quaternion()))
    });
  });
  const joint = name => {
    const j = joints.get(name);
    if (!j) throw Error("Missing URDF joint " + name);
    return j;
  };
  const missingDrive = new T.MeshStandardMaterial({color: 0x8998a8, roughness: .62, metalness: .2});
  const modules = model.modules.map(({azimuth}) => {
    // Match CAN ID by mount azimuth. The CAD numbering is 2,1,3 in CAN order.
    const id = [1,2,3].find(i => {
      const p = joint("steering_link_" + i).pivot;
      return Math.cos(Math.atan2(p.y, p.x) - azimuth) > .999;
    });
    const steer = joint("steering_link_" + id);
    const wheel = joint("wheel_link_" + id);
    const axle = wheel.direction;
    if (Math.abs(axle.z) > .001 || Math.abs(steer.direction.z) < .999) throw Error("Unexpected drive axes");
    // A positive spin rolls along axle × up.
    const zero = Math.atan2(-axle.x, axle.y), sign = Math.sign(steer.direction.z);
    const driveMeshes = [];
    steer.node.traverse(node => { if (node.isMesh) driveMeshes.push([node, node.material]); });
    return {id, steer, wheel, update({angle, spin, valid=true}) {
      for (const [node, original] of driveMeshes) node.material = valid ? original : missingDrive;
      const phi = angle - zero;
      steer.move(sign * phi);
      wheel.move(spin);
      // Gear angles are illustrative, from the same ratios as the Blender replay.
      joint("bevel_top_link_" + id).move(-spin / 4);
      joint("bevel_bottom_link_" + id).move(-spin / 4);
      joint("top_gear_link_" + id).move(-(phi - spin / 4) / model.steer_ratio);
      joint("bottom_gear_link_" + id).move((id === 1 ? 1 : -1) * (phi + spin / 4) / model.steer_ratio);
    }};
  });
  // Order and spelling match odom_roller_contact.JOINTS (J4/J5/J6).
  const rollers = ["oddom_wheel_link_2", "oddom_wheel_link_3", "oddom_wheel_limk_1"].map((name,i) => {
    const wheel = joint(name), slide = joint(wheel.node.parent.name);
    const sign = Math.sign(i === 0 ? -wheel.direction.x : wheel.direction.y);
    // Ground the nominal CAD wheels on a flat floor. Suspension travel isn't measured.
    slide.move((model.roller_radius - wheel.pivot.z) / slide.direction.z);
    return angle => wheel.move(sign * angle);
  });
  const mast = joint("link").node;
  const armMeshes = [];
  mast.traverse(node => {
    if (!node.isMesh) return;
    const original = node.material;
    const muted = new T.MeshStandardMaterial({color: 0x8998a8, roughness: .62, metalness: .2});
    armMeshes.push({node, original, muted});
  });
  function update(wheels, upper, reference, rollerSpin=[]) {
    modules.forEach((m, i) => m.update(wheels[i]));
    rollers.forEach((move,i)=>move(rollerSpin[i] ?? 0));
    mast.visible = !!upper || reference;
    if (!mast.visible) return;
    // A reference on a drive-only recording never supplies telemetry values.
    for (const {node, original, muted} of armMeshes) {
      node.material = upper?.theta_rad === 0 ? muted : original;
    }
    joint("link").move(upper ? upper.theta_rad : -355*pi/180);
    joint("z_link").move(upper ? upper.z_m : 0);
    joint("r_link").move(upper ? model.r_sum - upper.r_m : .125);
    joint("gripper_link").move(upper?.gripper_state === 2 ? model.gripper_open : 0);
  }
  return {root, modules, update};
}

function texture(size, draw) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  draw(canvas.getContext("2d"), size);
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  map.wrapS = map.wrapT = T.RepeatWrapping;
  return map;
}

function fieldGeometry(field, renderer) {
  const group = new T.Group();
  let seed = 97;
  const random = () => ((seed = Math.imul(seed, 1664525) + 1013904223 >>> 0) / 4294967296);
  const map = texture(1024, (ctx, n) => {
    ctx.fillStyle = "#2d333c";
    ctx.fillRect(0, 0, n, n);
    for (let i = 0; i < 90000; ++i) {
      ctx.fillStyle = random() > .5 ? "#ffffff0b" : "#00000022";
      ctx.fillRect(random()*n, random()*n, 2, 2);
    }
    for (let i=0; i<=10; ++i) {
      ctx.strokeStyle = i%5 ? "#929eae50" : "#a1aaba80";
      ctx.lineWidth = i%5 ? 1.15 : 1.55;
      ctx.beginPath();
      ctx.moveTo(i*n/10, 0); ctx.lineTo(i*n/10, n);
      ctx.moveTo(0, i*n/10); ctx.lineTo(n, i*n/10);
      ctx.stroke();
    }
  });
  map.repeat.set(32,32);
  map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
  const floor = new T.Mesh(new T.PlaneGeometry(32,32),
    new T.MeshStandardMaterial({map, roughness:.78, metalness:.11}));
  floor.receiveShadow = true;
  const wood = texture(256, (ctx,n) => {
    ctx.fillStyle = "#b58b60";
    ctx.fillRect(0,0,n,n);
    for (let i=0; i<2000; ++i) {
      ctx.fillStyle = random()>.5 ? "#47290f17" : "#ffd39c22";
      ctx.fillRect(random()*n-50,random()*n,10+random()*120,random()*1.8);
    }
  });
  const material = new T.MeshStandardMaterial({map:wood,roughness:.85});
  for (const [x,y,r,t] of field.timber) {
    const w=r-x,h=t-y;
    const bar = new T.Mesh(new T.BoxGeometry(Math.max(w,h),Math.min(w,h),.09),material);
    bar.position.set((x+r)/2,(y+t)/2,.045);
    if(h>w) bar.rotation.z=pi/2;
    bar.castShadow = bar.receiveShadow = true;
    group.add(bar);
  }
  for (const [key,[x,y,r,t]] of Object.entries(field.zones)) {
    const zone = new T.Mesh(new T.PlaneGeometry(r-x,t-y),new T.MeshBasicMaterial({
      color:key.startsWith("Red")?0xd4515a:0x3579de, transparent:true, opacity:.32, depthWrite:false
    }));
    zone.position.set((x+r)/2,(y+t)/2,.0007);
    group.add(zone);
  }
  return {floor, group};
}

function shadow(radius) {
  const map = texture(128, (ctx, n) => {
    const grad = ctx.createRadialGradient(64,64,0,64,64,64);
    grad.addColorStop(0,"#000000ab");
    grad.addColorStop(.57,"#00000070");
    grad.addColorStop(1,"#00000000");
    ctx.fillStyle = grad;
    ctx.fillRect(0,0,n,n);
  });
  const mesh = new T.Mesh(new T.PlaneGeometry(radius*2,radius*2),
    new T.MeshBasicMaterial({map,transparent:true,depthWrite:false}));
  mesh.position.z = .001;
  return mesh;
}

// Use triangles instead of a 1-device-pixel GL line, especially on phones.
function pathRibbon() {
  const geometry = new T.BufferGeometry();
  const positions = new T.Float32BufferAttribute(new Float32Array(600*6*3),3);
  const colors = new T.Float32BufferAttribute(new Float32Array(600*6*3),3);
  geometry.setAttribute("position",positions);
  geometry.setAttribute("color",colors);
  const ribbon = new T.Mesh(geometry,new T.MeshBasicMaterial({vertexColors:true,side:T.DoubleSide}));
  const full = new T.Color(mint), partial = new T.Color(0xffbe62);
  ribbon.frustumCulled = false;
  ribbon.update = (trail, partialTrail, radius) => {
    let n=0;
    for(let i=Math.max(1,trail.length-600);i<trail.length;i++) {
      const [x,y]=trail[i-1], [u,v]=trail[i];
      const dx=u-x, dy=v-y, length=Math.hypot(dx,dy);
      if(length<1e-6)continue;
      const color=partialTrail.has(i)||partialTrail.has(i-1)?partial:full;
      const a=-dy*radius/length, b=dx*radius/length;
      positions.setXYZ(n,x+a,y+b,.003);
      positions.setXYZ(n+1,x-a,y-b,.003);
      positions.setXYZ(n+2,u+a,v+b,.003);
      positions.setXYZ(n+3,x-a,y-b,.003);
      positions.setXYZ(n+4,u-a,v-b,.003);
      positions.setXYZ(n+5,u+a,v+b,.003);
      for(let j=0;j<6;++j)colors.setXYZ(n++,color.r,color.g,color.b);
    }
    positions.needsUpdate=colors.needsUpdate=true;
    geometry.setDrawRange(0,n);
  };
  return ribbon;
}

function laserPoints() {
  const geometry = new T.BufferGeometry();
  const object = new T.Points(geometry,new T.PointsMaterial({
    color:0x76c7ff,sizeAttenuation:false,transparent:true,depthWrite:false
  }));
  object.frustumCulled = false;
  const allocate = size => geometry.setAttribute("position",
    new T.Float32BufferAttribute(new Float32Array(3 * size), 3));
  allocate(360);
  object.write = (points, z) => {
    if (points.length > geometry.attributes.position.count) allocate(points.length);
    const attr = geometry.attributes.position;
    points.forEach(([x,y],i) => attr.setXYZ(i,x,y,z));
    attr.needsUpdate = true;
    geometry.setDrawRange(0,points.length);
  };
  return object;
}

function comparison(model, color) {
  const vertices = [], p = model.modules.map(m => [m.x, m.y, .065]);
  for (let i=0;i<3;i++) vertices.push(...p[i],...p[(i+1)%3],...p[i],0,0,.19);
  vertices.push(0,0,.12,.32,0,.12);
  const geometry = new T.BufferGeometry();
  geometry.setAttribute("position",new T.Float32BufferAttribute(vertices,3));
  const lines = new T.LineSegments(geometry,new T.LineDashedMaterial({
    color,dashSize:.024,gapSize:.013,transparent:true,depthTest:false,depthWrite:false
  }));
  lines.computeLineDistances();
  lines.renderOrder = 3;
  return lines;
}

export async function createCad(canvas, model) {
  const context = canvas.getContext("webgl2", {antialias:true, alpha:false, powerPreference:"low-power"});
  if (!context) throw Error("WebGL 2 unavailable");
  const response = await fetch("/static/robot.glb");
  if (!response.ok) throw Error("GLB " + response.status);
  const rig = await loadRobot(await response.arrayBuffer(), model);
  const renderer = new T.WebGLRenderer({canvas,context,antialias:true});
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  const camera = new T.PerspectiveCamera(32,1,.015,45);
  camera.up.copy(zAxis);
  const scene = new T.Scene();
  scene.background = new T.Color(0x10151b);
  scene.fog = new T.FogExp2(scene.background, .048);
  // White strip lights give the round motors and aluminum edges legible
  // reflections, without an external HDR file or a second scene pass.
  scene.environment = texture(256, (ctx,n) => {
    ctx.fillStyle="#262c38";ctx.fillRect(0,0,n,n);
    ctx.fillStyle="#dbe9ff";ctx.fillRect(0,0,n,45);
    ctx.fillStyle="#fff";
    for (const x of [12,65,130,194])ctx.fillRect(x,48,15,92);
    ctx.fillStyle="#9eafc5";ctx.fillRect(0,144,n,8);
  });
  scene.environment.mapping = T.EquirectangularReflectionMapping;
  scene.environmentRotation.x = pi/2;
  scene.environmentIntensity = 1.35;
  const {floor,group} = fieldGeometry(model.field, renderer);
  const light = new T.DirectionalLight(0xfff7e9,2.15);
  light.castShadow = true;
  light.shadow.mapSize.set(1024,1024);
  Object.assign(light.shadow.camera, {left:-.88,right:.88,top:.88,bottom:-.88,near:.5,far:6});
  light.shadow.normalBias = .0018;
  light.shadow.bias = -.0002;
  light.shadow.radius = 2.3;
  const rim = new T.DirectionalLight(0xd5ebff,1.75);
  rim.position.set(1.2,1.5,1.15);
  const sky = new T.HemisphereLight(0xf2f7ff,0x98aec6,1.10);
  sky.position.set(0,0,1);
  const body = new T.Group();
  body.add(rig.root, shadow(.38));
  for (const m of rig.modules) {
    const contact = shadow(.088);
    contact.position.set(m.steer.pivot.x,m.steer.pivot.y,.0012);
    body.add(contact);
  }
  const points = laserPoints();
  body.add(points);
  const trajectory = pathRibbon();
  const comparisons = [comparison(model,0xffbe62),comparison(model,0xd19cff)];
  scene.add(floor,group,body,sky,light,light.target,rim,trajectory,...comparisons);

  function draw(frame) {
    const {w,h,scale,target,az,el,dist,focal,pose,wheels,upper,reference,scan,trail,ghosts} = frame;
    const [x,y,yaw] = pose;
    const width = Math.round(w*scale), height = Math.round(h*scale);
    if (canvas.width!==width || canvas.height!==height) renderer.setSize(width,height,false);
    camera.fov = 360/pi * Math.atan(h/(2*focal));
    camera.aspect = w/h;
    camera.near = frame.wide ? .25 : .025;
    camera.far = Math.max(45,dist+12);
    camera.updateProjectionMatrix();
    camera.position.set(target[0]-dist*Math.cos(el)*Math.cos(az),
      target[1]-dist*Math.cos(el)*Math.sin(az),target[2]+dist*Math.sin(el));
    camera.lookAt(...target);
    body.position.set(x,y,0);
    body.rotation.z = yaw;
    rig.update(wheels,upper,reference,frame.rollerSpin);
    group.visible = frame.localized || frame.wide;
    scene.fog.density = frame.wide ? .005 : .048;
    floor.position.set(Math.round(x), Math.round(y), 0);
    light.position.set(x-1.1,y-1.45,2.6);
    light.target.position.set(x,y,0);
    points.material.size = scale*(frame.wide ? 2.1 : 2.8);
    points.material.depthTest = !frame.wide;
    points.write(scan,model.base_z+model.lidar[2]);
    trajectory.update(trail,frame.partialTrail,(frame.wide?1.2:1.65)*dist/focal);
    comparisons.forEach((shape,i) => {
      const p = ghosts[i];
      shape.visible = !!p;
      if (p) {
        shape.position.set(p[0],p[1],0);
        shape.rotation.z = p[2];
      }
    });
    renderer.render(scene,camera);
  }
  return {draw, pivots:rig.modules.map(m=>m.steer.pivot.toArray())};
}
