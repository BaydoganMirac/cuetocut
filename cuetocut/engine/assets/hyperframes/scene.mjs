// Trusted capture host. The scene program is never imported or evaluated by Node.
import {readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';

const [root, executablePath] = process.argv.slice(2);
const runtime = createRequire(resolve(root, 'package.json'));
const {parse} = runtime('acorn');
const {default: puppeteer} = await import(pathToFileURL(runtime.resolve('puppeteer-core')).href);
const {tree, css, js, frames, fps} = JSON.parse(await readFile('input.json', 'utf8'));

const math = new Set('sin cos tan atan atan2 asin acos abs min max round floor ceil sign sqrt pow hypot exp log trunc'.split(' '));
const api = new Set(['style', 'attr', 'text']);
const bad = () => { throw new Error('unsupported syntax'); };

// Check the exact JS program that will run in the opaque, offline child frame.
// No arbitrary member access, function values, dynamic imports or unbounded loops.
function validate(source) {
  const ast = parse(source, {ecmaVersion: 2022});
  let budget = 12000;
  const reserved = new Set([...api, 'Math', 't', 'frame', 'frames', 'fps']);
  function visit(n, names, cost = 1) {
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

try { validate(js); }
catch { process.stderr.write('SCENE_SYNTAX'); process.exit(2); }

const browser = await puppeteer.launch({
  executablePath, headless: true, pipe: true, userDataDir: resolve('profile'),
  args: ['--disable-background-networking', '--disable-extensions', '--no-first-run',
         '--disable-sync', '--js-flags=--max-old-space-size=96'],
  defaultViewport: {width:720, height:1280, deviceScaleFactor:1},
  timeout: 15000, protocolTimeout: 10000
});
const deadline = setTimeout(() => { browser.process()?.kill(); process.exit(3); }, 90000);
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
    globalThis.begin = () => document.body.replaceChildren(template.cloneNode(true));
  }, {css,tree});
  // Trusted primitives are closed over by the validated body. Reset the DOM on every seek.
  const draw = '(function(frame, frames, fps){ "use strict";\n' +
    'begin(); const t=frame/(frames-1);\n' +
    'const get=id=>document.getElementById(String(id));\n' +
    'const str=v=>{v=String(v);if(v.length>4096 || /url\\s*\\(|NaN|Infinity/i.test(v))throw Error();return v};\n' +
    'const style=(id,k,v)=>{get(id).style.setProperty(str(k),str(v))};\n' +
    'const text=(id,v)=>{get(id).textContent=str(v)};\n' +
    'const attr=(id,k,v)=>{if(!/^(x|y|x1|x2|y1|y2|cx|cy|r|rx|ry|width|height|d|points|transform|fill|stroke|stroke-width|stroke-dashoffset|stroke-dasharray|opacity)$/.test(k))throw Error();get(id).setAttribute(k,str(v))};\n' +
    '{\n' + js + '\n}})';

  for (let i=0; i<frames; i++) {
    await child.evaluate(draw + '(' + [i, frames, fps].join(',') + ')');
    const jpeg = await page.screenshot({type:'jpeg', quality:94, optimizeForSpeed:true});
    await writeFile(String(i).padStart(4, '0') + '.jpg', jpeg);
  }
} finally {
  await browser.close();
  clearTimeout(deadline);
}
