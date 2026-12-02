import type {Point, Transform} from "../rig/Transform";

export type Target = {entity: string; part?: string};
export type Anchor = {entity: string; anchor: string};
export type Entity = {id: string; asset_ref: string; transform: Transform; z_index: number};
export type Canvas = {width: number; height: number; fps: number; duration_frames: number; background: string};
export type Camera = {x?: number; y?: number; zoom?: number};
export type Ease = "linear" | "smooth";
export type Channel = "x" | "y" | "rotation" | "scale";
export type Key = {frame: number; value: number};
type Timed = {target: Target; start: number; end: number};
export type Motion = Timed & (
  | {type: "translate"; from: Point; to: Point; ease?: Ease}
  | {type: "rotate" | "scale"; from: number; to: number; ease?: Ease}
  | {type: "oscillate"; channel: Exclude<Channel, "scale">; amplitude: number; period: number; phase?: number}
  | {type: "keyframe"; channel: Channel; keys: Key[]; ease?: Ease}
  | {type: "follow_path"; points: Point[]; ease?: Ease}
  | {type: "roll_with_translation"; radius: number; initial?: number}
  | {type: "pose_cycle"; period: number; keys: Key[]}
  | {type: "pedal_cycle"; period: number; phase?: number}
);
export type Placement =
  | {type: "attach"; source: Anchor; destination: Anchor; offset?: Point}
  | {type: "pin"; source: Anchor; point: Point};
export type IKConstraint =
  | {type: "two_bone_ik"; rider: string; side: "near" | "far"; destination: Anchor; bend?: 1 | -1}
  | {type: "pedal_ik"; rider: string; bicycle: string; bend?: 1 | -1};
export type Constraint = Placement | IKConstraint;
export type Scene = {
  version: "evoanim.scene.v1"; canvas: Canvas; entities: Entity[]; constraints: Constraint[];
  motions: Motion[]; camera: Camera;
};
