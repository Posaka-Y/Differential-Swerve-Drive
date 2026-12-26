// All imports are bundled locally. Keep the WebGL dependency out of the 2D fallback.
export {
  BoxGeometry, BufferGeometry, CanvasTexture, Color, DirectionalLight, EquirectangularReflectionMapping,
  DoubleSide, Float32BufferAttribute, FogExp2, Group, HemisphereLight,
  LineDashedMaterial, LineSegments, Mesh, MeshBasicMaterial, MeshStandardMaterial,
  PCFShadowMap, PerspectiveCamera, PlaneGeometry, Points, PointsMaterial, Quaternion,
  RepeatWrapping, Scene, SRGBColorSpace, Vector3, WebGLRenderer
} from "three";
export { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
export { MeshoptDecoder } from "meshoptimizer/decoder";
