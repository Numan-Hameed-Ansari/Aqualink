/**
 * Interactive 3D representation of the AQUA LINK Multi-Parameter Water Quality Sonde.
 */

const SONDE_PARTS = [
  {
    id: "housing",
    label: "Waterproof Main Housing",
    zone: "Structural Zone 1",
    position: "Dark cylindrical rear barrel",
    role: "Houses the internal microcontroller unit (MCU), analog-to-digital signal conditioning boards, power management circuitry, and telemetry interface, sealed against water ingress.",
  },
  {
    id: "bulkhead",
    label: "White Protective Bulkhead",
    zone: "Structural Zone 2",
    position: "Stepped front polymer manifold",
    role: "Mechanically anchors all seven sensor rods in fixed spatial alignment while maintaining watertight O-ring compression seals around each probe shaft.",
  },
  {
    id: "rod1",
    label: "1. Temp & EC/TDS",
    zone: "Rod 1 · Sensor Array",
    position: "Upper-left brass/gold-tipped metallic rod",
    role: "Measures ambient water temperature (°C) and electrical conductivity (μS/cm), deriving TDS/salinity while providing real-time thermal compensation for neighboring sensors.",
  },
  {
    id: "rod2",
    label: "2. pH Sensor Probe",
    zone: "Rod 2 · Sensor Array",
    position: "Upper-middle sensing rod",
    role: "Measures hydrogen ion concentration (0–14 pH) to monitor water acidity and alkalinity.",
  },
  {
    id: "rod3",
    label: "3. ORP (Redox) Probe",
    zone: "Rod 3 · Sensor Array",
    position: "Upper-right sensing rod",
    role: "Measures Oxidation-Reduction Potential (mV) to assess oxidizing/reducing capacity and water sanitation quality.",
  },
  {
    id: "rod4",
    label: "4. Optical DO Sensor",
    zone: "Rod 4 · Sensor Array",
    position: "Left-lower sensing rod",
    role: "Measures dissolved oxygen levels (mg/L and % saturation) using optical luminescence without membrane maintenance.",
  },
  {
    id: "rod5",
    label: "5. Optical Turbidity (NTU)",
    zone: "Rod 5 · Sensor Array",
    position: "Center sensing rod",
    role: "Measures suspended particles and water cloudiness (NTU) via 90° scattered near-infrared light detection.",
  },
  {
    id: "rod6",
    label: "6. Water Level / Pressure",
    zone: "Rod 6 · Sensor Array",
    position: "Bottom-left transducer rod",
    role: "Measures hydrostatic pressure to determine real-time submersion depth and water level changes.",
  },
  {
    id: "rod7",
    label: "7. Ion-Selective (ISE)",
    zone: "Rod 7 · Sensor Array",
    position: "Bottom-right sensing rod",
    role: "Detects dissolved nutrient ions—specifically Ammonium (NH4+) and Nitrate (NO3−)—to track runoff and contamination.",
  },
];

document.addEventListener("DOMContentLoaded", () => {
  const container = document.getElementById("sonde-3d-container");
  const btnContainer = document.getElementById("sonde-part-buttons");
  const detailBox = document.getElementById("sonde-detail-box");
  if (!container || typeof THREE === "undefined") return;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x04070d);

  const camera = new THREE.PerspectiveCamera(42, container.clientWidth / container.clientHeight, 0.1, 100);
  camera.position.set(5.5, 2.8, 6.2);

  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setSize(container.clientWidth, container.clientHeight);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  container.appendChild(renderer.domElement);

  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.autoRotate = true;
  controls.autoRotateSpeed = 1.1;

  // Lighting
  scene.add(new THREE.AmbientLight(0xdbeafe, 0.75));
  const keyLight = new THREE.DirectionalLight(0xffffff, 1.1);
  keyLight.position.set(6, 8, 6);
  scene.add(keyLight);
  const rimLight = new THREE.DirectionalLight(0x38bdf8, 0.7);
  rimLight.position.set(-6, -3, -5);
  scene.add(rimLight);

  const sondeGroup = new THREE.Group();
  scene.add(sondeGroup);

  const interactiveMeshes = [];
  const meshByPartId = {};

  function registerPart(mesh, partId) {
    mesh.userData.partId = partId;
    interactiveMeshes.push(mesh);
    meshByPartId[partId] = mesh;
  }

  // 1. Main Waterproof Housing (dark cylinder along X axis)
  const housingGeo = new THREE.CylinderGeometry(0.95, 0.95, 3.6, 36);
  housingGeo.rotateZ(Math.PI / 2);
  const housingMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.35, metalness: 0.6 });
  const housing = new THREE.Mesh(housingGeo, housingMat);
  housing.position.set(1.4, 0, 0);
  sondeGroup.add(housing);
  registerPart(housing, "housing");

  // 2. White Protective Bulkhead (stepped cylinder)
  const bulkGeo = new THREE.CylinderGeometry(0.98, 0.98, 1.1, 36);
  bulkGeo.rotateZ(Math.PI / 2);
  const bulkMat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.25, metalness: 0.1 });
  const bulkhead = new THREE.Mesh(bulkGeo, bulkMat);
  bulkhead.position.set(-0.95, 0, 0);
  sondeGroup.add(bulkhead);
  registerPart(bulkhead, "bulkhead");

  // 3. Seven Sensor Rods protruding from front (-X)
  const rodConfigs = [
    { id: "rod1", y: 0.45, z: -0.32, color: 0xd97706, len: 1.65 }, // Brass/gold-tipped
    { id: "rod2", y: 0.48, z: 0.25, color: 0x38bdf8, len: 1.55 },
    { id: "rod3", y: 0.05, z: 0.52, color: 0x94a3b8, len: 1.45 },
    { id: "rod4", y: -0.35, z: -0.45, color: 0x22d3ee, len: 1.5 },
    { id: "rod5", y: 0.0, z: 0.0, color: 0x64748b, len: 1.7 },
    { id: "rod6", y: -0.5, z: 0.05, color: 0x475569, len: 1.35 },
    { id: "rod7", y: -0.32, z: 0.45, color: 0x0ea5e9, len: 1.55 },
  ];

  rodConfigs.forEach((rc) => {
    const geo = new THREE.CylinderGeometry(0.11, 0.11, rc.len, 24);
    geo.rotateZ(Math.PI / 2);
    const mat = new THREE.MeshStandardMaterial({ color: rc.color, roughness: 0.3, metalness: 0.7 });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(-1.5 - rc.len / 2 + 0.15, rc.y, rc.z);
    sondeGroup.add(mesh);
    registerPart(mesh, rc.id);
  });

  // Render buttons
  btnContainer.innerHTML = SONDE_PARTS.map(
    (p) => `<button type="button" class="btn btn-outline btn-sm sonde-part-btn" data-part="${escapeHtml(p.id)}">${escapeHtml(p.label)}</button>`
  ).join("");

  function selectPart(partId) {
    const part = SONDE_PARTS.find((p) => p.id === partId);
    if (!part) return;

    interactiveMeshes.forEach((m) => {
      m.material.emissive.setHex(m.userData.partId === partId ? 0x0284c7 : 0x000000);
      m.material.emissiveIntensity = m.userData.partId === partId ? 0.65 : 0;
    });

    btnContainer.querySelectorAll(".sonde-part-btn").forEach((b) => {
      b.classList.toggle("btn-primary", b.dataset.part === partId);
      b.classList.toggle("btn-outline", b.dataset.part !== partId);
    });

    detailBox.innerHTML = `
      <div class="diagnostic-meta">
        <span class="badge badge-live">${escapeHtml(part.zone)}</span>
        <strong>${escapeHtml(part.label)}</strong>
      </div>
      <div class="scope-pill">
        <strong>Array / Structural Position:</strong> ${escapeHtml(part.position)}
      </div>
      <p>${escapeHtml(part.role)}</p>
    `;
  }

  btnContainer.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-part]");
    if (btn) selectPart(btn.dataset.part);
  });

  // 3D Raycasting on click
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  renderer.domElement.addEventListener("click", (e) => {
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hits = raycaster.intersectObjects(interactiveMeshes);
    if (hits.length > 0) {
      selectPart(hits[0].object.userData.partId);
    }
  });

  const rotateBtn = document.getElementById("sonde-rotate-btn");
  rotateBtn.addEventListener("click", () => {
    controls.autoRotate = !controls.autoRotate;
    rotateBtn.textContent = controls.autoRotate ? "Pause Auto-Rotate" : "Resume Auto-Rotate";
  });

  document.getElementById("sonde-reset-btn").addEventListener("click", () => {
    camera.position.set(5.5, 2.8, 6.2);
    controls.target.set(0, 0, 0);
    controls.update();
  });

  window.addEventListener("resize", () => {
    if (!container.clientWidth) return;
    camera.aspect = container.clientWidth / container.clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(container.clientWidth, container.clientHeight);
  });

  selectPart("rod1");

  function animate() {
    requestAnimationFrame(animate);
    controls.update();
    renderer.render(scene, camera);
  }
  animate();
});
