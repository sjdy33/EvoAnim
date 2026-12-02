import {useMemo} from "react";
import {useCurrentFrame} from "remotion";
import {background} from "../rig/AssetRegistry";
import {cameraMatrix, compileScene} from "../compiler/compileScene";
import type {Scene} from "../compiler/types";
import {Bicycle} from "./Bicycle";
import {Pelican} from "./Pelican";
import {drawSvg} from "./SvgAsset";

export function SceneRenderer({scene}: {scene: Scene; seed: number}) {
  const frame = useCurrentFrame();
  const compile = useMemo(() => compileScene(scene), [scene]);
  const entities = compile(frame);
  const {width, height, background: bg} = scene.canvas;
  return <svg xmlns="http://www.w3.org/2000/svg" width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
    {bg === "promenade" ? <g transform={`scale(${width / 1280} ${height / 720})`}>
      {drawSvg({...background, tag: "g", attrs: {}})}</g> :
      <rect width={width} height={height} fill={bg}/>}
    <g transform={"matrix(" + cameraMatrix(scene).join(" ") + ")"}>
      {entities.map(({entity, rig}) => {
        if (entity.asset_ref !== "bicycle.side.v1") return null;
        const [a, b] = rig.world();
        const scale = Math.hypot(a, b);
        const [x, y] = rig.toWorld([184, 311]);
        return <g key={entity.id} fill="#795e43">
          <ellipse cx={x} cy={y + 2} rx={161 * scale} ry={6 * scale} opacity={0.11}/>
          <ellipse cx={x} cy={y + 2} rx={118 * scale} ry={3 * scale} opacity={0.10}/>
        </g>;
      })}
      {entities.map(({entity, rig}) => entity.asset_ref === "bicycle.side.v1" ?
        <Bicycle key={entity.id} rig={rig}/> : <Pelican key={entity.id} rig={rig}/>)}
    </g>
  </svg>;
}
