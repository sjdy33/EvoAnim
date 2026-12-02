import {getAsset} from "../rig/AssetRegistry";
import type {RigEngine} from "../rig/RigEngine";
import {SvgAsset} from "./SvgAsset";

export const Pelican = ({rig}: {rig: RigEngine}) => <SvgAsset svg={getAsset("pelican.side.v1").svg} rig={rig}/>;
