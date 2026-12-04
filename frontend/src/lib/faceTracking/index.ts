export {
  enrollFace,
  deleteFaceProfile,
  loadFaceProfiles,
  matchFace,
  faceSignatureFromLandmarks,
  type FaceProfile,
  type FaceMatch,
} from "./faceSignature";
export { useFaceTracker, type FaceFrame, type FaceTrackerStatus } from "./useFaceTracker";
export {
  enrollFaceAndLinkGraph,
  assertFaceSeen,
  captureFaceCrop,
} from "./linkFaceToGraph";
export {
  recordPresenceFact,
  presenceWouldEmit,
  resetPresenceGate,
} from "./presenceFacts";
