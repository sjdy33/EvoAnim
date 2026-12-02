import {Composition, registerRoot} from "remotion";
import fixture from "../../tasks/pelican_bicycle.scene.json";
import {validateScene} from "./compiler/SceneValidator";
import {SceneRenderer} from "./components/SceneRenderer";

const scene = validateScene(fixture);
const dimensions = ({width, height, fps, duration_frames}: typeof scene.canvas) =>
  ({width, height, fps, durationInFrames: duration_frames});

function Root() {
  return <Composition id="EvoAnim" component={SceneRenderer} {...dimensions(scene.canvas)}
    defaultProps={{scene, seed: 42}} calculateMetadata={({props}) => dimensions(validateScene(props.scene).canvas)}/>;
}

registerRoot(Root);
