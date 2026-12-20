// Trusted capture host. The scene program is never imported or evaluated by Node.
import {readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';

const [root, executablePath] = process.argv.slice(2);
const runtime = createRequire(resolve(root, 'package.json'));
const {parse} = runtime('acorn');
const {default: puppeteer} = await import(pathToFileURL(runtime.resolve('puppeteer-core')).href);
const probe = process.argv[4] === '--probe-three';
const probeGL = process.argv[4] === '--probe-webgl';
const {tree, css, js, three, orbit, program, frames, fps} = probe || probeGL ? {} : JSON.parse(await readFile('input.json', 'utf8'));

const math = new Set('sin cos tan atan atan2 asin acos abs min max round floor ceil sign sqrt pow hypot exp log trunc'.split(' '));
const api = new Set(['style', 'attr', 'text', 'ease', 'mix', 'camera', 'glow', 'shade']);
let at = 1;
const bad = () => { throw new Error('unsupported syntax'); };

// Check the exact JS program that will run in the opaque, offline child frame.
// No arbitrary member access, function values, dynamic imports or unbounded loops.
function validate(source) {
  const ast = parse(source, {ecmaVersion: 2022, locations:true});
  let budget = 12000;
  const reserved = new Set([...api, 'Math', 't', 'frame', 'frames', 'fps']);
  function visit(n, names, cost = 1) {
    at = n.loc.start.line;
    if ((budget -= cost) < 0) bad();
    const next = x => visit(x, names, cost);
    switch (n.type) {
      case 'Program':
      case 'BlockStatement': {
        const scope = new Set(names);
        for (const x of n.body) visit(x, scope, cost);
        return;
      }
      case 'VariableDeclaration':
        if (!['const','let'].includes(n.kind)) bad();
        for (const d of n.declarations) {
          if (d.id.type !== 'Identifier' || reserved.has(d.id.name) || names.has(d.id.name) || !d.init) bad();
          next(d.init);
          names.add(d.id.name);
        }
        return;
      case 'ForStatement': {
        // Only for (let i=0; i<integer; i++). Body assignments are not allowed.
        const {init, test, update, body} = n;
        if (init?.type !== 'VariableDeclaration' || init.kind !== 'let' || init.declarations.length !== 1) bad();
        const d = init.declarations[0], id = d.id.name;
        if (d.init?.type !== 'Literal' || d.init.value !== 0 ||
            test?.type !== 'BinaryExpression' || test.operator !== '<' ||
            test.left.type !== 'Identifier' || test.left.name !== id ||
            test.right.type !== 'Literal' || !Number.isInteger(test.right.value) ||
            test.right.value < 1 || test.right.value > 128 || update?.type !== 'UpdateExpression' ||
            update.operator !== '++' || update.argument.type !== 'Identifier' || update.argument.name !== id) bad();
        const local = new Set(names);
        visit(init, local, cost);
        visit(body, local, cost * test.right.value);
        return;
      }
      case 'ExpressionStatement': next(n.expression); return;
      case 'IfStatement':
        next(n.test); next(n.consequent); if (n.alternate) next(n.alternate); return;
      case 'ConditionalExpression': next(n.test); next(n.consequent); next(n.alternate); return;
      case 'Identifier': if (!names.has(n.name)) bad(); return;
      case 'Literal':
        if (!['string','number','boolean'].includes(typeof n.value)) bad();
        return;
      case 'TemplateLiteral': n.expressions.forEach(next); return;
      case 'UnaryExpression':
        if (!['+','-','!'].includes(n.operator)) bad();
        next(n.argument); return;
      case 'BinaryExpression':
      case 'LogicalExpression':
        if (!['+','-','*','/','%','**','>','>=','<','<=','===','!==','&&','||'].includes(n.operator)) bad();
        next(n.left); next(n.right); return;
      case 'MemberExpression':
        if (n.computed || n.object.type !== 'Identifier' || n.object.name !== 'Math' ||
            !['PI','E'].includes(n.property.name)) bad();
        return;
      case 'CallExpression': {
        const f = n.callee;
        if (!(f.type === 'Identifier' && api.has(f.name)) &&
            !(f.type === 'MemberExpression' && !f.computed && f.object.type === 'Identifier' &&
              f.object.name === 'Math' && math.has(f.property.name))) bad();
        n.arguments.forEach(next); return;
      }
      default: bad();
    }
  }
  visit(ast, new Set(['frame','frames','fps','t']));
}

try {
  if (program?.kind === 'three_code') {
    program.ast = parse(program.source, {ecmaVersion:2022, locations:true});
    delete program.source;
  } else if (!program && !three && !probe && !probeGL && !orbit) validate(js);
}
catch (e) { process.stderr.write('SCENE_SYNTAX:' + (e.loc?.line || at)); process.exit(2); }

const browser = await puppeteer.launch({
  executablePath, headless: true, pipe: true, userDataDir: resolve('profile'),
  args: ['--disable-background-networking', '--disable-extensions', '--no-first-run',
         '--disable-sync', '--js-flags=--max-old-space-size=96'],
  defaultViewport: {width:720, height:1280, deviceScaleFactor:1.5},
  timeout: 15000, protocolTimeout: 10000
});
const deadline = setTimeout(() => { browser.process()?.kill(); process.exit(3); }, 110000);
try {
  const page = await browser.newPage();
  const session = await page.createCDPSession();
  await session.send('Network.enable');
  await session.send('Network.emulateNetworkConditions', {
    offline:true, latency:0, downloadThroughput:0, uploadThroughput:0
  });
  await page.setRequestInterception(true);
  page.on('request', req => req.abort().catch(() => {}));
  await page.setContent('<!doctype html><style>*{margin:0;border:0}</style>' +
    '<iframe width="720" height="1280" sandbox="allow-scripts" ' +
    'srcdoc="<meta http-equiv=Content-Security-Policy content=&quot;default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'&quot;><body>"></iframe>');
  const child = page.mainFrame().childFrames()[0];
  if (!child || !(await child.evaluate(() => self.origin === 'null'))) throw new Error('Isolation failed');
  if (probe || three || program?.kind === 'three_code') {
    const bytes = await readFile(resolve(root, 'three-r180/three.cjs'));
    if (createHash('sha256').update(bytes).digest('hex') !==
        '2980c5831824f46d79a39a93feb70dd851538ce5b5480a6463883b319022c51f') throw Error('Three.js integrity');
    await child.evaluate('globalThis.THREE=(()=>{const exports={};\n'+bytes.toString('utf8')+'\nreturn exports})()');
  }
  if (probeGL) {
    if (!await child.evaluate(() => !!document.createElement('canvas').getContext('webgl2'))) throw Error('WebGL2');
  } else if (program) {
    // Pass only shader text or a parsed JS tree as data. Never evaluate generated JS.
    await child.evaluate(await readFile(new URL('program.js', import.meta.url), 'utf8'));
    let frame = 0;
    try {
      await child.evaluate(spec => globalThis.prepareProgram(spec), program);
      const draw = i => child.evaluate(x => globalThis.paintProgram(x), i/(frames-1));
      const samples = new Map();
      for (frame of [0, Math.floor(frames/2), frames-1]) samples.set(frame, await draw(frame));
      for (frame=0; frame<frames; frame++) {
        const jpg = samples.get(frame) || await draw(frame);
        await writeFile(String(frame).padStart(4, '0') + '.jpg', Buffer.from(jpg,'base64'));
      }
    } catch (error) {
      const reason = error.message.match(/CTC_PROGRAM:([^\r\n]{1,170})/)?.[1] || 'drawing failed';
      process.stderr.write('PROGRAM_ERROR:'+frame+':'+reason.replace(/[^A-Za-z0-9_(). ,:+-]/g,' ')+'\n');
      throw error;
    }
  } else if (orbit) {
    // No authored code, markup or network requests. Decode verified map bytes locally.
    await child.evaluate(await readFile(new URL('orbit.js', import.meta.url), 'utf8'));
    await child.evaluate(spec => globalThis.prepareOrbit(spec), orbit);
    for (let i=0; i<frames; i++) {
      const jpg = await child.evaluate(p => globalThis.drawOrbit(p), i/frames);
      await writeFile(String(i).padStart(4, '0') + '.jpg', Buffer.from(jpg, 'base64'));
    }
  } else if (probe || three) {
    const setup = await readFile(new URL('stage.js', import.meta.url), 'utf8');
    await child.evaluate(setup);
    await child.evaluate(spec => globalThis.stage(spec), three || null);
    for (let i = 0; i < (frames || 0); i++) {
      await child.evaluate(t => globalThis.paintFrame(t), i / (frames - 1));
      const jpeg = await page.screenshot({type:'jpeg', quality:94, optimizeForSpeed:true});
      await writeFile(String(i).padStart(4, '0') + '.jpg', jpeg);
    }
  } else await captureWeb(child, page);
} finally {
  await browser.close();
  clearTimeout(deadline);
}

async function captureWeb(child, page) {
  await child.evaluate(({css, tree}) => {
    const style = document.createElement('style');
    style.textContent = 'body{margin:0;width:720px;height:1280px;overflow:hidden;font:32px Segoe UI,sans-serif}' +
      css + '\n*,*::before,*::after{animation:none!important;transition:none!important}';
    document.head.append(style);
    function make(node, svg = false) {
      svg ||= node.tag === 'svg';
      const el = svg ? document.createElementNS('http://www.w3.org/2000/svg', node.tag)
                     : document.createElement(node.tag);
      for (const [k,v] of Object.entries(node.attrs)) el.setAttribute(k,v);
      el.textContent = node.text;
      for (const sub of node.children) el.append(make(sub, svg));
      return el;
    }
    const template = make(tree);
    const attributes = new Set(('x y x1 x2 y1 y2 cx cy r rx ry width height d points transform fill stroke ' +
      'stroke-width stroke-linecap stroke-linejoin stroke-dasharray stroke-dashoffset opacity fill-opacity ' +
      'stroke-opacity fill-rule text-anchor font-size font-weight').split(' '));
    function fail(code, id) {
      const safe = /^[a-zA-Z][\w-]{0,49}$/.test(id) ? id : 'unknown';
      throw new Error('CTC_' + code + ':' + safe);
    }
    const str = value => {
      const s = String(value);
      if (s.length > 4096 || /url\s*\(|NaN|Infinity|\\|image-set\s*\(|\/\*/i.test(s)) fail('VALUE','value');
      return s;
    };
    const get = id => document.getElementById(String(id).replace(/^#/,'')) || fail('ID',id);
    const mix = (a,b,p) => a+(b-a)*p;
    globalThis.toolsForFrame = () => {
      document.body.replaceChildren(template.cloneNode(true));
      return {
        mix,
        ease: p => {p=Math.max(0,Math.min(1,p)); return p*p*p*(10+p*(6*p-15));},
        style: (id,k,v) => get(id).style.setProperty(str(k),str(v)),
        text: (id,v) => {get(id).textContent=str(v);},
        attr: (id,k,v) => {
          if (!attributes.has(k)) fail('ATTR',k);
          get(id).setAttribute(k,str(v));
        },
        camera: (id,x,y,z) => {
          if (!(z>=1 && z<=6)) fail('ZOOM',id);
          const s=get(id).style;
          s.transformOrigin='0 0';
          s.transform=str('translate('+(360-x*z)+'px,'+(530-y*z)+'px) scale('+z+')');
        },
        glow: (id,color,radius) => {
          if (!/^#[0-9a-f]{6}$/i.test(color) || !(radius>=0 && radius<=45)) fail('GLOW',id);
          get(id).style.filter='drop-shadow(0 0 '+Number(radius)+'px '+color+')';
        },
        shade: (id,light,mid,dark) => {
          // Generate local paint servers here. The program cannot supply a URL or fragment.
          const el=get(id), svg=el.ownerSVGElement;
          if (!svg || ![light,mid,dark].every(c=>/^#[0-9a-f]{6}$/i.test(c))) fail('SHADE',id);
          const element = tag => document.createElementNS('http://www.w3.org/2000/svg',tag);
          const gradient=element('radialGradient');
          gradient.id='_light_'+el.id;
          gradient.setAttribute('cx','31%');
          gradient.setAttribute('cy','25%');
          gradient.setAttribute('r','79%');
          for (const [offset,color] of [[0,light],[.54,mid],[.94,dark],[1,mid]]) {
            const stop=element('stop');
            stop.setAttribute('offset',offset);
            stop.setAttribute('stop-color',color);
            gradient.append(stop);
          }
          document.getElementById(gradient.id)?.remove();
          svg.prepend(gradient);
          el.style.fill='url(#'+gradient.id+')';
        }
      };
    };
  }, {css,tree});
  // Trusted primitives are closed over by the validated body. Reset the DOM on every seek.
  const draw = '(function(frame, frames, fps){ "use strict";\n' +
    'const t=frame/(frames-1);\n' +
    'const {style,attr,text,mix,ease,camera,glow,shade}=globalThis.toolsForFrame();\n' +
    '{\n' + js + '\n}})';

  async function seek(i) {
    try {
      await child.evaluate(draw + '(' + [i, frames, fps].join(',') + ')');
    } catch (e) {
      const code = e.message.match(/CTC_(ID|ATTR|VALUE|ZOOM|GLOW|SHADE):[\w-]{1,50}/)?.[0] || 'CTC_DRAW:frame';
      process.stderr.write('SCENE_FRAME:' + i + ':' + code + '\n');
      throw e;
    }
  }
  // Inspect the endpoints and the middle before encoding a potentially costly shot.
  for (const i of [0, Math.floor(frames/2), frames-1]) await seek(i);
  for (let i=0; i<frames; i++) {
    await seek(i);
    const jpeg = await page.screenshot({type:'jpeg', quality:97, optimizeForSpeed:true});
    await writeFile(String(i).padStart(4, '0') + '.jpg', jpeg);
  }
}
