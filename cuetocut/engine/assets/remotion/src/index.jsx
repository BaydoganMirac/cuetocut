import React from 'react';
import {AbsoluteFill, Composition, registerRoot, useCurrentFrame, useVideoConfig} from 'remotion';

// Same coordinate space and phase boundaries as schematic.progress_at.
const progress = (phase, t, cycle) => {
  const [a, b] = {follow: [.22, .86], effect: [.45, .9], linear: [0, 1]}[phase] ?? [.12, .84];
  let u = Math.max(0, Math.min(1, (t - a) / (b - a)));
  if (cycle) u = 1 - Math.abs(2 * u - 1);
  if (phase === 'linear') return u;
  if (phase === 'accelerate') return u * u;
  if (phase === 'brake') return 1 - (1 - u) ** 2;
  return (1 - Math.cos(Math.PI * u)) / 2;
};

const Layer = ({layer, t, cycle, colors, background, bar}) => {
  const {shape, points, end_points, phase, text} = layer;
  const p = progress(phase, t, cycle);
  const xy = points.map(({x, y}, i) => {
    const end = end_points[i];
    return end ? [x + (end.x - x) * p, y + (end.y - y) * p] : [x, y];
  });
  const [[x, y], [u, v] = []] = xy;
  const color = '#' + colors[layer.color];
  if (shape === 'label') {
    const size = Math.min(30, Math.max(12, 2 * Math.min(x - 16, 704 - x) / (.58 * text.length)));
    return <text x={x} y={y} fill={color} fontFamily="Segoe UI, sans-serif" fontWeight="650"
      fontSize={size} textAnchor="middle" dominantBaseline="central" stroke={background}
      strokeWidth={color === background ? 0 : 3} paintOrder="stroke">{text}</text>;
  }
  if (shape === 'polygon') return <polygon fill={color} points={xy.join(' ')} />;
  if (shape === 'rectangle') return <rect fill={color} x={Math.min(x, u)} y={Math.min(y, v)}
    width={Math.abs(u - x) * (bar ? p : 1)} height={Math.abs(v - y)} />;
  if (shape === 'ellipse') return <ellipse fill={color} cx={(x + u) / 2} cy={(y + v) / 2}
    rx={Math.abs(x - u) / 2} ry={Math.abs(y - v) / 2} />;
  const length = Math.hypot(u - x, v - y);
  if (length < 1) return null;
  const angle = Math.atan2(v - y, u - x) * 180 / Math.PI;
  const double = shape === 'dimension';
  const arrow = double || shape === 'arrow';
  const head = Math.min(14, length / (double ? 3 : 2));
  return <g transform={`translate(${x},${y}) rotate(${angle})`} fill={color}>
    <line x1={double ? head / 2 : 0} x2={length - (arrow ? head / 2 : 0)} stroke={color}
      strokeWidth={4} strokeDasharray={shape === 'dashed_line' ? '10 8' : undefined} />
    {arrow && <path transform={`translate(${length})`} d={`M0 0 L-${head} -6 v12 Z`} />}
    {double && <path d={`M0 0 L${head} -6 v12 Z`} />}
  </g>;
};

function Diagram({design, colors, preview = false}) {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const background = '#' + colors[design.background];
  const t = frame / Math.max(1, durationInFrames - 1);
  const isBar = (layer) => layer.shape === 'rectangle' && layer.color !== 'pale' &&
    design.layers.some(track => track.shape === 'rectangle' && track.color === 'pale' &&
      track.points[0].x === layer.points[0].x && track.points[0].y === layer.points[0].y);
  return <AbsoluteFill style={{background}}>
    <svg width="100%" height="100%" viewBox="0 0 720 1280">
      {preview && <g fontFamily="Segoe UI, sans-serif">
        <defs><pattern id="grid" width={36} height={36} patternUnits="userSpaceOnUse">
          <circle cx={18} cy={18} r={1.2} fill="#426076"/>
        </pattern></defs>
        <rect x={36} y={337} width={648} height={640} fill="url(#grid)"/>
        <path fill="#83F3CF" d="M65 109h12v34H65z M83 101h12v42H83z M101 116h12v27h-12z"/>
        <text x={130} y={140} fill="#F3F6EE" fontWeight={600} fontSize={36}>CueToCut</text>
        <text x={655} y={139} textAnchor="end" fill="#A5BFCF" fontSize={22} letterSpacing={4}>MEKANİK</text>
        <path d="M65 181H655 M65 1027H655" stroke="#35566B" strokeWidth={2}/>
        <text x={65} y={274} fill="#F3F6EE" fontSize={64} fontWeight={650}>Piston hareketi</text>
        {Array.from({length: 19}, (_, i) => <line key={i} stroke="#66889C" strokeWidth={2}
          x1={i % 3 ? 146 : 133} x2={162} y1={410 + i * 26} y2={410 + i * 26}/>)}
        <text x={65} y={1094} fill="#83F3CF" fontSize={28} fontWeight={600}>Gaz hacmi</text>
        <rect x={65} y={1124} width={590} height={12} rx={6} fill="#35566B"/>
        <rect x={65} y={1124} width={590 * (323 - 258 * progress('action', t, true)) / 323}
          height={12} rx={6} fill="#83F3CF"/>
      </g>}
      {design.layers.map((layer, i) => <Layer key={i} layer={layer} colors={colors}
        t={t} background={background} bar={isBar(layer)}
        cycle={design.ending === 'return_to_opening_pose'}/>)}
    </svg>
  </AbsoluteFill>;
}

// Opening Studio without input props gives a working, editable scene.
const pts = (values) => values.map(([x, y]) => ({x, y}));
const layer = (shape, color, points, end = [], text = '') =>
  ({shape, color, points: pts(points), end_points: pts(end), text, phase: 'action'});
const example = {
  fps: 24, frames: 96, preview: true,
  colors: {ink:'0A1B28', steel:'35566B', mint:'83F3CF', paper:'F3F6EE', orange:'FF8557'},
  design: {background: 'ink', ending: 'return_to_opening_pose', layers: [
    layer('dashed_line', 'steel', [[360,385],[360,918]]),
    layer('rectangle', 'steel', [[193,402],[209,885]]),
    layer('rectangle', 'steel', [[511,402],[527,885]]),
    layer('rectangle', 'mint', [[209,402],[511,733]], [[209,402],[511,475]]),
    layer('rectangle', 'paper', [[193,389],[527,410]]),
    layer('rectangle', 'paper', [[345,815],[375,936]], [[345,557],[375,936]]),
    layer('rectangle', 'paper', [[209,733],[511,822]], [[209,475],[511,564]]),
    layer('line', 'steel', [[209,751],[511,751]], [[209,493],[511,493]]),
    layer('ellipse', 'ink', [[340,766],[380,806]], [[340,508],[380,548]]),
    layer('ellipse', 'orange', [[349,775],[371,797]], [[349,517],[371,539]]),
    layer('dimension', 'orange', [[582,410],[582,733]], [[582,410],[582,475]]),
    layer('label', 'ink', [[360,571]], [[360,442]], 'Gaz'),
  ]},
};

const Root = () => <Composition id="CueToCutDiagram" component={Diagram} width={720} height={1280}
  fps={example.fps} durationInFrames={example.frames} defaultProps={example}
  calculateMetadata={({props}) => ({fps: props.fps, durationInFrames: props.frames})} />;
registerRoot(Root);
