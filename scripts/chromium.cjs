// Chrome for macOS uses ANGLE Metal. Retain the existing Linux Edge defaults.
const {chromium}=require(process.env.PLAYWRIGHT||'playwright-core');
const mac=process.platform==='darwin';
const chromePath='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

function launchChromium(args=[]){
  return chromium.launch({
    executablePath:process.env.EDGE||process.env.CHROME||(mac?chromePath:'/usr/bin/microsoft-edge'),
    headless:true,
    ignoreDefaultArgs:mac?['--headless=old']:undefined,
    args:[...(mac?['--headless=new','--use-gl=angle','--use-angle=metal']:['--use-gl=angle','--use-angle=gl']),...args]
  });
}

module.exports={launchChromium,chromePath};
