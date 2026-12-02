export type Joint = {part: string; min: number; max: number};

export const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
export const constrain = (angle: number, joint?: Joint) => joint ? clamp(angle, joint.min, joint.max) : angle;
