import {validateScene} from "./SceneValidator";

export const parseScene = (text: string) => validateScene(JSON.parse(text) as unknown);
