// Timings and copy come from the user's JSON script. No media or external fonts.
import React from "react";
import {AbsoluteFill, Composition, Easing, interpolate, registerRoot, Sequence,
  useCurrentFrame, useVideoConfig} from "remotion";

const ease = {extrapolateLeft: "clamp", extrapolateRight: "clamp",
  easing: Easing.bezier(.16, 1, .30, 1)};
const type = "Arial, sans-serif";
const ink = "#101820";
const fit = (text, maxWidth, limit) => {
  const ctx = document.createElement("canvas").getContext("2d");
  ctx.font = `700 100px ` + type;
  return Math.min(limit, maxWidth * 100 / Math.max(1, ctx.measureText(text).width));
};

const Row = ({text, index, delay, accent, unit, span}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const tick = frame - delay;
  return <div style={{
    display: "flex", padding: unit * .019, alignItems: "center",
    color: "#fcfcff", background: ink, borderRadius: unit * .017,
    gap: unit * .025, marginBottom: unit * .012, height: unit * .094,
    opacity: interpolate(tick, [0, .13 * fps], [0, 1], ease),
    translate: interpolate(tick, [0, .34 * fps], [`${-unit * .08}px`, "0px"], ease)
  }}>
    <strong style={{color: accent, fontSize: unit * .041, fontVariantNumeric: "tabular-nums"}}>
      {String(index + 1).padStart(2, "0")}
    </strong>
    <div style={{fontSize: fit(text, span - .148 * unit, .048 * unit)}}>{text}</div>
  </div>;
};

const Card = ({item, accent}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const u = Math.min(width, height);
  const x = item.x * width;
  const y = item.y * height;
  const opacity = Math.min(
    interpolate(frame, [0, Math.min(item.frames * .22, .16 * fps)], [0, 1], ease),
    interpolate(frame, [item.frames - Math.min(item.frames * .2, .15 * fps), item.frames], [1, 0], ease)
  );
  const travel = interpolate(frame, [0, .34 * fps], [u * .048, 0], ease);
  const span = Math.min(width * .82, u * 1.15);
  if (item.kind === "list") {
    const top = Math.min(y, height - item.rows.length * .106 * u - .08 * height);
    return <div style={{position: "absolute", left: Math.min(x, .92 * width - span),
      top, width: span, opacity}}>
      {item.rows.map((row, i) => <Row key={i} index={i} text={row.text} delay={row.delay}
        unit={u} span={span} accent={accent}/>)}
    </div>;
  }
  if (item.kind === "callout") {
    const side = x < width / 2 ? 1 : -1;
    const labelWidth = Math.min(.38 * width, u * .58);
    const left = side > 0 ? x + .06 * u : x - labelWidth - .06 * u;
    const top = y + (y < height / 2 ? .14 : -.14) * u;
    return <AbsoluteFill style={{opacity}}>
      <svg width={width} height={height}>
        <line x1={x} y1={y} x2={left + labelWidth / 2} y2={top} stroke={accent}
          strokeWidth={u * .004} pathLength="1" strokeDasharray="1"
          strokeDashoffset={interpolate(frame, [0, .23 * fps], [1, 0], ease)}/>
        <circle cx={x} cy={y} r={u * .014} fill={ink} stroke={accent} strokeWidth={u * .006}/>
      </svg>
      <div style={{position: "absolute", top: top - u * .047, left, background: accent, color: ink,
        fontSize: fit(item.text, labelWidth - .035 * u, .05 * u), width: labelWidth,
        lineHeight: `${u * .094}px`, textAlign: "center", borderRadius: u * .012,
        translate: `0px ${travel}px`}}>{item.text}</div>
    </AbsoluteFill>;
  }
  return <div style={{
    position: "absolute", background: ink, color: "white", padding: u * .027, width: span,
    borderLeft: `${.011 * u}px solid ${accent}`, borderRadius: .009 * u,
    left: Math.min(x, .92 * width - span), top: Math.min(y, height * .92 - .21 * u),
    translate: `0px ${travel}px`, boxSizing: "border-box", opacity
  }}>
    <div style={{fontSize: fit(item.text, span - .075 * u, .068 * u)}}>{item.text}</div>
    {item.detail && <div style={{color: accent, marginTop: u * .009,
      fontSize: fit(item.detail, span - .075 * u, .042 * u)}}>{item.detail}</div>}
  </div>;
};

const Motion = ({items, accent}) => <AbsoluteFill
  style={{fontFamily: type, fontWeight: 700, whiteSpace: "nowrap", lineHeight: 1.14}}>
  {items.map((item, index) => <Sequence key={index} from={item.from} durationInFrames={item.frames}
    name={item.kind + " " + (index + 1)}>
    <Card item={item} accent={item.accent || accent}/>
  </Sequence>)}
</AbsoluteFill>;

const Root = () => <Composition id="Motion" component={Motion}
  defaultProps={{width: 1080, height: 1920, fps: 30, frames: 90, accent: "#8ef4bf",
    items: [{kind: "lower-third", text: "Reel Studio", detail: "Motion graphics",
      from: 0, frames: 90, x: .08, y: .68}]}}
  calculateMetadata={({props}) => ({
    width: props.width, height: props.height, fps: props.fps, durationInFrames: props.frames
  })}/>;

registerRoot(Root);
