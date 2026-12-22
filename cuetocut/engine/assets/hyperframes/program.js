// Trusted offline browser stage. Shader source only reaches WebGL, JS arrives as an Acorn tree.
(() => {
  'use strict';
  const fail = message => { throw new Error('CTC_PROGRAM:' + message); };
  const W = 1080, H = 1920;
  const vertex = '#version 300 es\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0.,1.);}';
  const helpers = [
    'float hash21(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}',
    'float noise2(vec2 p){vec2 i=floor(p),u=fract(p);u=u*u*(3.-2.*u);return mix(mix(hash21(i),hash21(i+vec2(1,0)),u.x),mix(hash21(i+vec2(0,1)),hash21(i+1.),u.x),u.y);}',
    'mat2 rot(float a){float s=sin(a),c=cos(a);return mat2(c,s,-s,c);}',
    'float fbm(vec2 p){float v=0.,a=.5;for(int i=0;i<4;i++){v+=a*noise2(p);p=rot(.71)*p*2.03+3.7;a*=.5;}return v;}'
  ].join('\n');

  function checkShader(source) {
    // Reject macros, resource access, mutable loop bounds and unbounded control flow.
    const src = source.replace(/\/\*[\s\S]*?\*\/|\/\/[^\r\n]*/g, s => s.replace(/[^\r\n]/g,' '));
    if (/[^ -~\r\n\t]|[#\\[\]]|\bctc\w*/.test(src)) fail('GLSL: ASCII only, no directives, ctc names or arrays');
    if (/\b(?:while|do|discard|switch|layout|uniform|sampler\w*|gl_\w*|texture\w*|image\w*|atomic\w*|struct|main|out|inout)\b/.test(src))
      fail('GLSL: use pure math only, no uniforms, textures, while or main');
    if (!/\bvec3\s+paint\s*\(\s*vec2\s+\w+\s*,\s*float\s+\w+\s*\)\s*{/.test(src))
      fail('GLSL needs vec3 paint(vec2 p, float t)');
    let cost = 0, checked = '', cursor = 0;
    for (const m of src.matchAll(/\bfor\b/g)) {
      const code = src.slice(m.index);
      const loop = /^for\s*\(\s*int\s+(\w+)\s*=\s*0\s*;\s*\1\s*<\s*([1-9]\d?)\s*;\s*(?:\1\s*\+\+|\+\+\s*\1)\s*\)\s*\{/.exec(code);
      if (!loop || +loop[2] > 48 || (cost += +loop[2]) > 96)
        fail('GLSL loop must be for(int i=0;i<12;i++){...}, literal cap 48');
      let j = loop[0].length, depth = 1;
      for (; j < code.length && depth; j++) depth += (code[j] === '{') - (code[j] === '}');
      const body = code.slice(loop[0].length,j);
      if (depth || /\bfor\b/.test(body))
        fail('GLSL: no nested loops or changing a loop counter');
      // The untrusted body can only see a separate copy of the real loop counter.
      checked += src.slice(cursor,m.index) + 'for(int ctcI=0;ctcI<'+loop[2]+';ctcI++){int '+loop[1]+'=ctcI;'
        + '\n'.repeat((loop[0].match(/\n/g)||[]).length);
      cursor = m.index+loop[0].length;
    }
    return checked+src.slice(cursor);
  }

  // Inverse-project a screen ray onto a plane in the reference camera's space.
  // Inverse depth 0 = horizon, 1 = subject. The pivot stays put during an orbit.
  const projection = [
    'uniform vec4 ctcTravel;',
    'vec2 viewPlane(vec2 pos,float invDepth){',
    ' float d=clamp(invDepth,0.,1.6),c=cos(ctcTravel.w),s=sin(ctcTravel.w);',
    ' vec2 origin=ctcTravel.xy+vec2(2.*s,0.);',
    ' vec2 ray=vec2(c*pos.x-2.*s,pos.y)/max(.3,c+.5*s*pos.x);',
    ' return origin*d+ray*(1.-d*(ctcTravel.z+1.-c));',
    '}'
  ].join('\n');

  function shader(canvas, {source, colors, rig}) {
    const src = checkShader(source);
    const gl = canvas.getContext('webgl2',{alpha:false,antialias:false,preserveDrawingBuffer:true});
    if (!gl) fail('WebGL 2 unavailable');
    const program = gl.createProgram();
    const palette = ['ink','paper','mint','orange','steel','outline','teal','pale'].map(name => {
      const rgb = colors[name].match(/../g).map(v => (parseInt(v,16)/255).toFixed(6));
      return 'const vec3 '+name+'=vec3('+rgb.join(',')+');';
    }).join('\n');
    const fragment = '#version 300 es\nprecision highp float;\nuniform float ctcTime,phase;uniform int beat;out vec4 ctcPixel;\n'
      + palette + '\n' + helpers + '\n' + (rig ? projection : '') + '\n#line 1\n' + src +
      '\nvoid main(){vec2 uv=(gl_FragCoord.xy-vec2(540.,960.))/960.;ctcPixel=vec4(clamp(paint(uv,ctcTime),0.,1.),1.);}';
    for (const [type,code] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s,code);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s,gl.COMPILE_STATUS)) fail('GLSL '+gl.getShaderInfoLog(s));
      gl.attachShader(program,s);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) fail('GLSL '+gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const loc = name => gl.getUniformLocation(program,name);
    return (t,beat,phase,travel) => {
      gl.uniform1f(loc('ctcTime'),t);
      if (rig) gl.uniform4fv(loc('ctcTravel'),travel);
      gl.uniform1f(loc('phase'),phase);
      gl.uniform1i(loc('beat'),beat);
      gl.drawArrays(gl.TRIANGLES,0,3);
      if (gl.isContextLost()) fail('WebGL context lost. Simplify the shader');
    };
  }

  globalThis.prepareProgram = spec => {
    const {index,count,timing,rig} = spec;
    if (rig && (!Array.isArray(rig) || rig.length!==count || !rig[index] ||
        rig.some(row=>!Array.isArray(row)||row.length!==4||row.some(x=>!Number.isFinite(x)||Math.abs(x)>.2))))
      fail('Bad camera path');
    const canvas = document.createElement('canvas');
    canvas.width=W;
    canvas.height=H;
    const draw = spec.kind === 'webgl' ? shader(canvas,spec) : threeProgram(canvas,spec);
    globalThis.paintProgram = phase => {
      const t = timing ? (timing.offset + phase*(timing.length-1))/(timing.total-1) : (index+phase)/count;
      const u = Math.min(1,Math.max(0,phase/.84));
      const eased = u*u*u*(10+u*(-15+6*u));
      const travel = [0,0,0,0];
      if (rig) for(let i=0;i<=index;i++) for(let j=0;j<4;j++)
        travel[j]+=rig[i][j]*(i===index?eased:1);
      draw(t,index,phase,travel);
      return canvas.toDataURL('image/jpeg',.976).split(',')[1];
    };
  };


  // Interpreter for a small subset of Three.js. No property traversal outside typed lists,
  // prototype access, arbitrary constructors, native function values or eval.
  const names = s => new Set(s.split(' '));
  const maths = names('sin cos tan atan atan2 asin acos abs min max round floor ceil sign sqrt pow hypot exp log trunc cbrt');
  const materials = names('MeshStandardMaterial MeshBasicMaterial MeshPhysicalMaterial');
  const options = names('color emissive emissiveIntensity metalness roughness clearcoat clearcoatRoughness opacity transparent side flatShading wireframe depthWrite blending');
  const lights = names('DirectionalLight PointLight AmbientLight');
  const vectors = names('position rotation scale');
  const axes = names('x y z');
  const rotation = names('rotateX rotateY rotateZ');
  const translation = names('translateX translateY translateZ');
  const col = v => Number.isInteger(v) && v>=0 && v<=0xffffff || typeof v==='string' && /^#[\da-f]{6}$/i.test(v);
  const num = x => Number.isFinite(x) && Math.abs(x)<=1e9;
  const primitive = x => typeof x === 'boolean' || num(x) || typeof x === 'string' && x.length<=64;
  const ops = {
    '+':(a,b)=>a+b, '-':(a,b)=>a-b, '*':(a,b)=>a*b, '/':(a,b)=>a/b, '%':(a,b)=>a%b,
    '**':(a,b)=>a**b, '<':(a,b)=>a<b, '>':(a,b)=>a>b, '<=':(a,b)=>a<=b, '>=':(a,b)=>a>=b,
    '==':(a,b)=>a===b, '!=':(a,b)=>a!==b, '===':(a,b)=>a===b, '!==':(a,b)=>a!==b
  };
  const geometry = {
    // First segment argument, highest segment counts per dimension, max parameter count.
    BoxGeometry:[3,[32,32,32],6], SphereGeometry:[1,[96,64],7],
    CylinderGeometry:[3,[96,48],8], ConeGeometry:[2,[96,48],7],
    TorusGeometry:[2,[48,128],5], TorusKnotGeometry:[2,[180,36],6],
    PlaneGeometry:[2,[96,96],4], CircleGeometry:[1,[128],4], RingGeometry:[2,[160,32],6],
    CapsuleGeometry:[2,[24,64,24],5], IcosahedronGeometry:[1,[6],2],
    OctahedronGeometry:[1,[6],2], DodecahedronGeometry:[1,[6],2], BufferGeometry:[0,[],0]
  };

  function threeProgram(canvas,{ast,colors,rig}) {
    const T=globalThis.THREE;
    const renderer=new T.WebGLRenderer({canvas,antialias:true,preserveDrawingBuffer:true,alpha:false});
    renderer.setSize(W,H,false);
    const palette=Object.create(null);
    for (const key of Object.keys(colors)) palette[key]=parseInt(colors[key],16);
    return (t,beat,phase,travel) => {
      const scene=new T.Scene(), camera=new T.PerspectiveCamera(42,W/H,.05,250);
      scene.background=new T.Color(palette.ink);
      camera.position.z=9;
      const key=new T.DirectionalLight(0xfff0d9,2.6), rim=new T.DirectionalLight(palette.mint,2.4);
      key.position.set(-4,6,5);
      rim.position.set(4,2,-5);
      scene.add(new T.HemisphereLight(0xfff6f0,0x7185af,1.45),key,rim);

      let line=1, budget=220000, objects=0, lamps=0, depth=0, vertices=0;
      const shapes=new Set(), paints=new Set(), functions=new Map();
      const bad = what => fail('Three.js line '+line+' - '+what);
      const require = (ok,what) => { if(!ok) bad(what); };
      const number = x => {require(num(x),'finite number required');return x;};
      const numbers = args => {require(args.every(num),'expected numeric arguments');};
      const limit = (x,max) => require(Number.isInteger(x) && x>=0 && x<=max,'segment limit '+max);
      const tick = n => {
        line=n.loc.start.line;
        if (--budget<0) bad('frame operation limit - reduce loops and mesh subdivisions');
      };
      const construct = (name,args) => {
        const [a,b,c,d]=args;
        if (name==='Group'||name==='Mesh'||lights.has(name)) {
          require(++objects<=450,'object limit');
          if (name==='Group') return new T.Group();
          if (name==='Mesh') {
            require(shapes.has(a)&&paints.has(b),'Mesh needs geometry and material');
            return new T.Mesh(a,b);
          }
          require(++lamps<=6 && col(a),'light count or color');
          numbers(args.slice(1));
          return new T[name](...args);
        }
        if (name==='Vector2'||name==='Vector3') {
          numbers(args);
          return new T[name](...args);
        }
        if (name==='Color'||name==='Fog'||name==='FogExp2') {
          require(col(a) || name==='Color' && args.length===3 && args.every(num),'color');
          numbers(args.slice(1));
          return new T[name](...args);
        }
        if (materials.has(name)) {
          require(paints.size<180 && (a===undefined || a && Object.getPrototypeOf(a)===null),'material options');
          for (const [k,v] of Object.entries(a||{})) {
            require(options.has(k),'material option '+k);
            require(k==='color'||k==='emissive' ? col(v)||v instanceof T.Color : num(v)||typeof v==='boolean', 'material value '+k);
          }
          const material=new T[name](a);
          paints.add(material);
          return material;
        }
        if (name==='CatmullRomCurve3') {
          require(Array.isArray(a)&&a.length>=2&&a.length<=256&&a.every(p=>p instanceof T.Vector3),'curve points');
          require(c===undefined || ['centripetal','chordal','catmullrom'].includes(c),'curve type');
          return new T.CatmullRomCurve3(a.slice(),!!b,c,d===undefined ? .5 : number(d));
        }
        if (name==='Float32BufferAttribute') {
          require(Array.isArray(a)&&a.length<=30000&&a.length%3===0&&b===3,'position array');
          vertices+=a.length/3;
          require(vertices<=260000,'geometry complexity');
          numbers(a);
          return new T.Float32BufferAttribute(a,3);
        }
        require(shapes.size<180,'geometry count');
        let shape;
        if (name==='LatheGeometry') {
          require(Array.isArray(a)&&a.length>=2&&a.length<=128&&a.every(p=>p instanceof T.Vector2),'lathe points');
          numbers(args.slice(1));
          limit(b??12,96);
          shape=new T.LatheGeometry(...args);
        } else if (name==='TubeGeometry') {
          require(a instanceof T.CatmullRomCurve3,'tube curve');
          limit(b??64,180);
          limit(d??8,32);
          shape=new T.TubeGeometry(a,b,c===undefined?1:number(c),d,!!args[4]);
        } else {
          require(Object.hasOwn(geometry,name),'unsupported constructor '+name);
          const [start,counts,arity]=geometry[name];
          require(args.length<=arity && args.every(v=>num(v)||typeof v==='boolean'),name+' parameters');
          counts.forEach((cap,i)=>{if(start+i<args.length) limit(args[start+i],cap);});
          shape=new T[name](...args);
        }
        shapes.add(shape);
        vertices+=shape.attributes.position?.count||0;
        require(vertices<=260000,'geometry complexity');
        return shape;
      };
      function read(o,k) {
        if (Array.isArray(o)) {
          if (k==='length') return o.length;
          require(Number.isInteger(k)&&k>=0&&k<o.length,'array index');
          return o[k];
        }
        if (o===palette && Object.hasOwn(palette,k)) return palette[k];
        if (o instanceof T.Object3D && (vectors.has(k)||k==='visible'||o instanceof T.Mesh&&['geometry','material'].includes(k))) return o[k];
        if ((o instanceof T.Vector2||o instanceof T.Vector3||o instanceof T.Euler) && axes.has(k)) return o[k];
        if (paints.has(o) && options.has(k)) return o[k];
        bad('property '+k);
      }
      function assign(o,k,v) {
        if (o===scene && k==='background' && v instanceof T.Color) scene.background=v;
        else if (o===scene && k==='fog' && (v instanceof T.Fog || v instanceof T.FogExp2)) scene.fog=v;
        else if (o instanceof T.Object3D && k==='visible') o.visible=!!v;
        else if ((o instanceof T.Vector2||o instanceof T.Vector3||o instanceof T.Euler)&&axes.has(k)) o[k]=number(v);
        else if (paints.has(o) && options.has(k) && typeof o[k]==='number') o[k]=number(v);
        else bad('assignment '+k);
        return v;
      }
      function call(o,k,args) {
        const [a,b]=args;
        if (Array.isArray(o) && k==='push') {
          require(o.length+args.length<=30000,'array length exceeds 30000');
          require(args.every(x=>primitive(x)||x instanceof T.Vector2||x instanceof T.Vector3||x instanceof T.Object3D
                  ||paints.has(x)||shapes.has(x)||Array.isArray(x)&&x.length<=256&&x.every(primitive)),
                  'push expects numbers, coordinate tuples, vectors, objects, geometries or materials');
          return o.push(...args);
        }
        if (o instanceof T.Object3D) {
          if (k==='add') {
            for (const obj of args) {
              require(obj instanceof T.Object3D && obj!==scene && obj!==camera,'add expects object');
              for (let parent=o;parent;parent=parent.parent) require(parent!==obj,'cyclic group');
              o.add(obj);
            }
            return o;
          }
          if (k==='lookAt' && a instanceof T.Vector3) {o.lookAt(a);return o;}
          if (k==='fitSegment') {
            // Unlike lookAt (world space), both endpoints are in the mesh parent's
            // coordinates. Map the local unit Y axis onto the segment before parenting.
            require(o instanceof T.Mesh && args.length===6,'fitSegment needs a mesh and two xyz points');
            numbers(args);
            const [x,y,z,X,Y,Z]=args;
            const axis=new T.Vector3(X-x,Y-y,Z-z);
            const length=number(axis.length());
            require(length>1e-7,'fitSegment endpoints must differ');
            o.position.set((x+X)/2,(y+Y)/2,(z+Z)/2);
            o.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),axis.divideScalar(length));
            o.scale.y=length;
            return o;
          }
          if (k==='lookAt' || rotation.has(k) || translation.has(k)) {
            numbers(args);
            o[k](...args);
            return o;
          }
        }
        if (o instanceof T.Vector3||o instanceof T.Euler||o instanceof T.Vector2) {
          if (k==='copy' && a instanceof o.constructor) return o.copy(a);
          if (k==='setScalar' && !(o instanceof T.Euler)) return o.setScalar(number(a));
          if (k==='set') {
            numbers(args);
            require(args.length===(o instanceof T.Vector2 ? 2:3),'vector dimension');
            return o.set(...args);
          }
        }
        if (shapes.has(o)) {
          if (rotation.has(k)||k==='translate'||k==='scale') {numbers(args);return o[k](...args);}
          if (k==='setAttribute'&&a==='position'&&b instanceof T.Float32BufferAttribute) return o.setAttribute(a,b);
          if (k==='setIndex'&&Array.isArray(a)&&a.length<=30000&&a.every(i=>Number.isInteger(i)&&i>=0&&i<(o.attributes.position?.count||0))) return o.setIndex(a);
          if (k==='computeVertexNormals') {o.computeVertexNormals();return o;}
        }
        bad('method '+k);
      }

      const root = new Map(Object.entries({t,beat,phase,palette,scene,camera}));
      const scope = (outer,name) => {
        for(let env=outer;env;env=env.parent) if(env.has(name)) return env;
        bad('unknown variable '+name);
      };
      const local = parent => Object.assign(new Map(),{parent});
      function expression(n,env) {
        tick(n);
        const ev = x => expression(x,env);
        const name = n.type==='MemberExpression' ? (n.computed ? ev(n.property) : n.property.name) : '';
        switch(n.type) {
          case 'Literal': require(primitive(n.value),'literal');return n.value;
          case 'Identifier': return scope(env,n.name).get(n.name);
          case 'ArrayExpression': return n.elements.map(ev);
          case 'ObjectExpression': {
            const data=Object.create(null);
            for (const field of n.properties) {
              const k=field.key?.name??field.key?.value;
              require(field.kind==='init'&&!field.computed&&options.has(k),'material option '+k);
              data[k]=ev(field.value);
            }
            return data;
          }
          case 'UnaryExpression': {
            const x=ev(n.argument);
            if (n.operator==='!') return !x;
            if (n.operator==='-') return -number(x);
            if (n.operator==='+') return number(x);
            break;
          }
          case 'BinaryExpression': {
            const a=ev(n.left), b=ev(n.right);
            require(Object.hasOwn(ops,n.operator) && (num(a)&&num(b) ||
                    ['===','!==','==','!='].includes(n.operator)),'numeric operator '+n.operator);
            const result=ops[n.operator](a,b);
            require(primitive(result),'invalid math');
            return result;
          }
          case 'ConditionalExpression': return ev(n.test)?ev(n.consequent):ev(n.alternate);
          case 'LogicalExpression':
            if (n.operator==='&&') return ev(n.left)&&ev(n.right);
            if (n.operator==='||') return ev(n.left)||ev(n.right);
            break;
          case 'NewExpression':
            require(n.callee.type==='MemberExpression'&&!n.callee.computed&&n.callee.object.name==='THREE','use new THREE.Class');
            return construct(n.callee.property.name,n.arguments.map(ev));
          case 'MemberExpression': {
            if(n.computed) require(Number.isInteger(name),'numeric array indexing only');
            if (n.object.name==='Math' && ['PI','E'].includes(name)) return Math[name];
            if (n.object.name==='THREE' && ['DoubleSide','AdditiveBlending','FrontSide','BackSide'].includes(name)) return T[name];
            return read(ev(n.object),name);
          }
          case 'AssignmentExpression':
          case 'UpdateExpression': {
            const lhs=n.left||n.argument;
            require(lhs.type==='Identifier'||lhs.type==='MemberExpression'&&!lhs.computed,'assignment');
            const id=lhs.name||lhs.property.name;
            const isVar=lhs.type==='Identifier';
            const o=isVar?scope(env,id):ev(lhs.object);
            require(!isVar||!o.constants?.has(id),'read-only '+id);
            let v=n.right?ev(n.right):1;
            if(n.operator!=='=') {
              const op=n.operator[0];
              require(['+','-','*','/'].includes(op),'assignment operator');
              const old=number(isVar?o.get(id):read(o,id));
              v=number(ops[op](old,number(v)));
              if(n.type==='UpdateExpression'&&!n.prefix) {
                if(isVar) o.set(id,v);
                else assign(o,id,v);
                return old;
              }
            }
            if(isVar) o.set(id,v);
            else assign(o,id,v);
            return v;
          }
          case 'CallExpression': {
            const f=n.callee;
            if(f.type==='MemberExpression'&&!f.computed) {
              const method=f.property.name;
              if(f.object.name==='Math'&&maths.has(method)) {
                const args=n.arguments.map(ev);
                numbers(args);
                return number(Math[method](...args));
              }
              return call(ev(f.object),method,n.arguments.map(ev));
            }
            const args=n.arguments.map(ev);
            if(f.name==='mix') {numbers(args);return number(args[0]+(args[1]-args[0])*args[2]);}
            if(f.name==='ease') {const p=Math.min(1,Math.max(0,number(args[0])));return p*p*(3-2*p);}
            const fn=functions.get(f.name);
            require(fn && ++depth<=12,'function '+f.name);
            const child=local(root);
            fn.params.forEach((param,i)=>{
              const p=param.type==='AssignmentPattern'?param.left:param;
              require(p.type==='Identifier','simple function parameters');
              child.set(p.name,args[i]??(param.right?expression(param.right,child):undefined));
            });
            const returned=statement(fn.body,child);
            depth--;
            return returned?.value;
          }
        }
        bad('unsupported expression '+n.type);
      }
      function statement(n,env) {
        tick(n);
        const ev = x => expression(x,env);
        switch(n.type) {
          case 'FunctionDeclaration': case 'EmptyStatement': return;
          case 'BlockStatement': {
            const child=local(env);
            for(const x of n.body) {
              const result=statement(x,child);
              if(result) return result;
            }
            return;
          }
          case 'VariableDeclaration':
            for (const d of n.declarations) {
              require(d.id.type==='Identifier'&&!env.has(d.id.name),'variable declaration');
              env.set(d.id.name,d.init?ev(d.init):undefined);
              if(n.kind==='const') (env.constants??=new Set()).add(d.id.name);
            }
            return;
          case 'ExpressionStatement': ev(n.expression);return;
          case 'ReturnStatement': return {value:n.argument?ev(n.argument):undefined};
          case 'IfStatement':
            if (ev(n.test)) return statement(n.consequent,env);
            if (n.alternate) return statement(n.alternate,env);
            return;
          case 'ForStatement': {
            require(n.init?.type==='VariableDeclaration' && n.test && n.update,'bounded for loop');
            const child=local(env);
            statement(n.init,child);
            for(let i=0;expression(n.test,child);i++) {
              require(i<256,'loop limit 256');
              const result=statement(n.body,child);
              if(result) return result;
              expression(n.update,child);
            }
            return;
          }
          default: bad('unsupported statement '+n.type);
        }
      }
      try {
        root.constants=new Set(root.keys());
        for(const n of ast.body) if(n.type==='FunctionDeclaration') functions.set(n.id.name,n);
        for(const n of ast.body) statement(n,root);
        let triangles=0,meshes=0;
        scene.traverse(obj=>{
          require(obj.position.toArray().every(num)&&obj.scale.toArray().every(num)&&obj.quaternion.toArray().every(num),'invalid transform');
          if(obj instanceof T.Mesh) {
            meshes++;
            const g=obj.geometry;
            require(g.attributes.position,'empty geometry');
            triangles+=(g.index?.count||g.attributes.position.count)/3;
          }
        });
        require(meshes>0 && triangles<=300000,'empty scene or triangle limit');
        if(rig){
          const [x,y,z,yaw]=travel;
          const distance=camera.position.length();
          const halfHeight=distance*Math.tan(camera.fov*Math.PI/360);
          camera.translateX(x*halfHeight+distance*Math.sin(yaw));
          camera.translateY(y*halfHeight);
          camera.translateZ(-distance*(z+1-Math.cos(yaw)));
          camera.rotateY(yaw);
        }
        renderer.render(scene,camera);
        if(renderer.getContext().isContextLost()) bad('WebGL context lost');
      } catch(error) {
        if(error.message?.startsWith('CTC_PROGRAM:')) throw error;
        bad('invalid geometry or parameters');
      } finally {
        for (const item of shapes) item.dispose();
        for (const item of paints) item.dispose();
        renderer.renderLists.dispose();
      }
    };
  }
})();
