// Trusted offline Three.js stage. Model output consists solely of bounded mesh data.
globalThis.stage = spec => {
  const T = globalThis.THREE;
  const renderer = new T.WebGLRenderer({antialias:true, preserveDrawingBuffer:true});
  renderer.setPixelRatio(window.devicePixelRatio);
  renderer.setSize(720,1280);
  if (!spec) {
    renderer.render(new T.Scene(), new T.PerspectiveCamera());
    renderer.dispose();
    return;
  }
  document.body.style.margin = '0';
  document.body.append(renderer.domElement);
  const world = new T.Scene();
  const camera = new T.PerspectiveCamera(43, 720/1280, 0.1, 70);
  const color = key => new T.Color('#' + spec.colors[key]);
  world.background = color('ink');
  world.add(new T.HemisphereLight(0xfff8ed, 0x8294b3, 1.55));
  const key = new T.DirectionalLight(0xfff3dd, 2.55);
  key.position.set(-4,6,5);
  const rim = new T.DirectionalLight(color('mint'), 3.2);
  rim.position.set(4,2,-5);
  world.add(key,rim);
  const shapes = {
    sphere: new T.SphereGeometry(.5,40,24), box: new T.BoxGeometry(),
    cylinder: new T.CylinderGeometry(.5,.5,1,48), cone: new T.ConeGeometry(.5,1,48),
    ring: new T.TorusGeometry(.355,.145,24,80), crystal: new T.IcosahedronGeometry(.5,0)
  };
  // The director specifies full local extents. In particular a torus's natural
  // depth is twice its tube radius, so an unscaled stack would have gaps.
  for (const shape of Object.values(shapes)) {
    shape.computeBoundingBox();
    const extent = shape.boundingBox.getSize(new T.Vector3());
    shape.scale(1/extent.x, 1/extent.y, 1/extent.z);
  }
  const materials = new Map();
  const objects = spec.parts.map(part => {
    const id = part.color + part.finish;
    if (!materials.has(id)) {
      const c = color(part.color);
      const metal = part.finish === 'metal';
      materials.set(id,new T.MeshStandardMaterial({
        color:c, metalness:metal ? .42 : .06, roughness:metal ? .34 : .62,
        emissive:part.finish === 'luminous' ? c.clone().multiplyScalar(.56) : 0
      }));
    }
    const mesh = new T.Mesh(shapes[part.shape], materials.get(id));
    mesh.scale.set(...part.size);
    world.add(mesh);
    return mesh;
  });
  const radians = T.MathUtils.degToRad;
  const lerp = T.MathUtils.lerp;
  globalThis.paintFrame = t => {
    const u = t*t*(3-2*t);
    const az = radians(lerp(spec.yaw, spec.end_yaw, u));
    const el = radians(spec.elevation);
    const distance = lerp(10,spec.end_distance,u);
    camera.position.set(Math.sin(az)*Math.cos(el), Math.sin(el), Math.cos(az)*Math.cos(el));
    camera.position.multiplyScalar(distance);
    camera.lookAt(0,0,0);
    camera.setViewOffset(720,1280,0,76,720,1280);
    objects.forEach((mesh,i) => {
      const p = spec.parts[i];
      const v = Math.max(0, Math.min(1, (t-p.start)/(p.stop-p.start)));
      const f = p.easing === 'linear' ? v : v*v*(3-2*v);
      const tween = (a,b) => a.map((x,k) => lerp(x,b[k],f));
      mesh.position.set(...tween(p.position,p.end_position));
      mesh.rotation.set(...tween(p.rotation,p.end_rotation).map(radians));
    });
    renderer.render(world,camera);
    if (renderer.getContext().isContextLost()) throw Error('WebGL context lost');
  };
};
