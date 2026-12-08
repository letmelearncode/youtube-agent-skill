import React from "react";
import {Composition} from "remotion";
import {Scene} from "./Scene";
export const Root: React.FC = () => (<>
  <Composition id="Land" component={Scene} durationInFrames={300} fps={30} width={1920} height={1080} />
  <Composition id="Port" component={Scene} durationInFrames={300} fps={30} width={1080} height={1920} />
  <Composition id="Land1440" component={Scene} durationInFrames={300} fps={30} width={2560} height={1440} />
</>);
