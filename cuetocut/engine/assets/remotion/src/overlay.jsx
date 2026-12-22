import React from 'react';
import {AbsoluteFill, Composition, registerRoot, useCurrentFrame} from 'remotion';

const clamp = n => Math.min(1, Math.max(0, n));
const smooth = x => clamp(x)**2 * (3 - 2*clamp(x));
const ease = x => 1 - (1 - clamp(x))**3;

function Overlay({frames, label, palette, type, count, index, sweep}) {
  const f = useCurrentFrame();
  const release = smooth((frames - f - 1) / 6);
  const show = ease((f+1) / 10);
  const ink = '#' + palette.ink;
  const accent = '#' + (index===count ? palette.orange : palette.mint);
  const weight = React.useMemo(() => {
    const ctx = document.createElement('canvas').getContext('2d');
    ctx.font = '750 100px "Segoe UI", Arial, sans-serif';
    return ctx.measureText(label).width/100;
  }, [label]);
  const font = Math.min(type==='title' ? 51 : 43, 478/Math.max(1,weight));
  const width = Math.min(521,Math.max(155, weight*font+44));
  const x = (324-width/2);
  const front = -110 + 940*smooth(f/Math.max(1,sweep-1));
  return <AbsoluteFill style={{backgroundColor:'transparent'}}>
    <svg width={720} height={1280} viewBox="0 0 720 1280">
      <defs><clipPath id="reveal"><rect x={x} y="186" width={width*show} height="110"/></clipPath></defs>
      {sweep>0 && f<sweep-1 && <g transform={`translate(${front},0) skewX(-4)`}>
        <rect x="-22" y="0" width="27" height="1280" fill={ink} opacity=".72"/>
        <rect x="3" y="0" width="5" height="1280" fill={accent}/>
      </g>}
      {label && <g opacity={release} transform={`translate(0,${10*(1-release)})`}>
        <g clipPath="url(#reveal)">
          <rect x={x} y="193" width={width} height="89" rx="12" fill={ink} opacity=".95"/>
          <rect x={x} y="211" width="4" height="48" rx="2" fill={accent}/>
          <foreignObject x={x+10} y="193" width={width-20} height="82">
            <div dir="auto" style={{height:'100%',display:'flex',alignItems:'center',justifyContent:'center',
              fontFamily:'Segoe UI, Arial, sans-serif',fontWeight:750,color:'#'+palette.paper,
              whiteSpace:'nowrap',fontSize:font, transform:`translateY(${14*(1-ease((f-1)/9))}px)`,
              opacity:smooth((f+1)/7)}}>{label}</div>
          </foreignObject>
          {Array.from({length:count},(_,i)=>{
            const step = (width-36)/count;
            return <g key={i}>
              <rect x={x+18+i*step} y="268" width={step-5} height="3" rx="1.5" fill={accent} opacity=".24"/>
              {i<index && <rect x={x+18+i*step} y="268" width={(step-5)*(i+1===index?clamp(f/(frames-7)):1)}
                height="3" rx="1.5" fill={accent}/>}
            </g>;
          })}
        </g>
      </g>}
    </svg>
  </AbsoluteFill>;
}

const Root = () => <Composition id="CueToCutOverlay" component={Overlay} width={720} height={1280}
  durationInFrames={48} fps={24} calculateMetadata={({props})=>({durationInFrames:props.frames,fps:props.fps})}/>;
registerRoot(Root);
