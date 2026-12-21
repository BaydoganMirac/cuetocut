const {bundle} = require('@remotion/bundler');
const {selectComposition, renderMedia} = require('@remotion/renderer');
const path = require('node:path');
const fs = require('node:fs');

async function main() {
  const [output, browserExecutable] = process.argv.slice(2);
  const inputProps = JSON.parse(fs.readFileSync(0, 'utf8'));
  if (!output || !browserExecutable) throw new Error('Missing render destination or browser');
  const serveUrl = await bundle({
    entryPoint: path.join(__dirname, 'src/index.jsx'),
    outDir: path.join(path.dirname(output), 'bundle'),
    rootDir: __dirname,
  });
  const options = {serveUrl, browserExecutable, inputProps, logLevel: 'error'};
  const composition = await selectComposition({...options, id: 'CueToCutDiagram'});
  await renderMedia({
    ...options, composition, outputLocation: output, codec: 'h264',
    concurrency: 2, crf: 17, muted: true, imageFormat: 'png', overwrite: false,
  });
}
main().catch((error) => {console.error(error.message); process.exitCode = 1;});
