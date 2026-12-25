// Executed only on an offline blank page. The argument is validated JSON, never source code.
(spec) => {
  const T = window.THREE;
  const renderer = new T.WebGLRenderer({ antialias: true, alpha: false });
  renderer.setSize(spec.width, spec.height, false);
  const scene = new T.Scene();
  scene.background = new T.Color(spec.background);
  const camera = new T.PerspectiveCamera(40, spec.width / spec.height, 0.01, 500);
  const updates = [];

  // Interpolate each channel independently. An omitted channel does not interrupt its motion.
  function track(data, name, initial, set) {
    const points = [{ t: 0, value: data[name] ?? initial }];
    for (const key of data.keys ?? []) {
      if (!(name in key)) continue;
      if (key.t === 0) points.length = 0;
      points.push({ t: key.t, value: key[name] });
    }
    set(points[0].value);
    if (points.length === 1) return;
    let i = 0;
    updates.push(t => {
      while (i + 1 < points.length && t >= points[i + 1].t) i++;
      const a = points[i], b = points[i + 1];
      if (!b) return set(a.value);
      const k = (t - a.t) / (b.t - a.t);
      const mix = (x, y) => x + k * (y - x);
      set(Array.isArray(a.value) ? a.value.map((x, j) => mix(x, b.value[j])) : mix(a.value, b.value));
    });
  }

  let target;
  const lens = spec.camera ?? {};
  track(lens, "position", [0, 0, 5], v => camera.position.set(...v));
  track(lens, "target", [0, 0, 0], v => { target = v; });
  track(lens, "fov", 40, v => { camera.fov = v; camera.updateProjectionMatrix(); });
  scene.add(new T.HemisphereLight(0xffffff, 0x65758b, 0.72));
  for (const data of spec.lights ?? [
    { position: [-3, 4, 5], intensity: 2.6 },
    { position: [2, 1, -3], intensity: 2.0, color: "#cddfff" },
  ]) {
    const Light = data.type === "point" ? T.PointLight : T.DirectionalLight;
    const light = new Light(data.color ?? "#ffffff");
    track(data, "position", [-3, 4, 5], v => light.position.set(...v));
    track(data, "intensity", data.type === "point" ? 40 : 2.6, v => { light.intensity = v; });
    scene.add(light);
  }

  const geometry = {
    sphere: () => new T.SphereGeometry(0.5, 48, 32),
    torus: () => new T.TorusGeometry(0.39, 0.11, 24, 96),
    cylinder: () => new T.CylinderGeometry(0.5, 0.5, 1, 48),
    cone: () => new T.ConeGeometry(0.5, 1, 48),
    box: () => new T.BoxGeometry(),
    plane: () => new T.PlaneGeometry(),
  };
  const shared = new Map();
  for (const data of spec.objects) {
    if (!shared.has(data.shape)) shared.set(data.shape, geometry[data.shape]());
    const material = new T.MeshStandardMaterial({
      color: data.color ?? "#ffffff", metalness: data.metalness ?? 0.1,
      roughness: data.roughness ?? 0.5, ...(data.shape === "plane" ? {side: T.DoubleSide} : {}),
    });
    const mesh = new T.Mesh(shared.get(data.shape), material);
    track(data, "position", [0, 0, 0], v => mesh.position.set(...v));
    track(data, "scale", [1, 1, 1], v => mesh.scale.set(...v));
    track(data, "rotation", [0, 0, 0], v => mesh.rotation.set(...v.map(x => x * Math.PI / 180)));
    scene.add(mesh);
  }
  window.renderFrame = t => {
    for (const update of updates) update(t);
    camera.lookAt(...target);
    renderer.render(scene, camera);
    if (renderer.getContext().isContextLost()) throw new Error("WebGL 上下文丢失");
    return renderer.domElement.toDataURL("image/jpeg", 0.98).split(",")[1];
  };
  return T.REVISION;
}
