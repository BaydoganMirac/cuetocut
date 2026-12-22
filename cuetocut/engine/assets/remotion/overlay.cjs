// Only the shipped component is bundled. Reuse the selected project's exact dependencies.
const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');
const root = process.cwd();
const local = createRequire(path.join(root, 'package.json'));
const {bundle} = local('@remotion/bundler');
const {renderFrames, selectComposition} = local('@remotion/renderer');

async function run() {
  const [dir, browserExecutable] = process.argv.slice(2);
  const inputProps = JSON.parse(fs.readFileSync(0, 'utf8'));
  const serveUrl = await bundle({
    entryPoint: path.join(__dirname, 'src/overlay.jsx'),
    outDir: path.join(dir, 'bundle'), rootDir: root,
    webpackOverride: config => ({...config, resolve: {
      ...config.resolve, modules: [path.join(root, 'node_modules'), 'node_modules']
    }}),
  });
  const options = {serveUrl, browserExecutable, inputProps, logLevel: 'error'};
  const composition = await selectComposition({...options, id:'CueToCutOverlay'});
  await renderFrames({...options, composition, imageFormat:'png', outputDir:null,
    concurrency:2, muted:true, onStart:()=>{}, onFrameUpdate:()=>{},
    onFrameBuffer:(bytes, frame)=>fs.writeFileSync(path.join(dir, frame+'.png'), bytes)});
}
run().catch(error=>{console.error(error.message); process.exitCode=1;});
