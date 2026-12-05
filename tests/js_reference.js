// Runs the WEBSITE's own engine and rule-mapping code on test robos and prints the trades as JSON.
const fs=require('fs');const site=process.argv[2];
const html=fs.readFileSync(site,"utf8").replace(/\r\n/g,"\n");
const eng=html.match(/<script id="engine">([\s\S]*?)<\/script>/)[1];
const ENGINE=eval(eng+';ENGINE');const E=ENGINE;
const ui=html.match(/<script>\n\{([\s\S]*?)\n\}\n<\/script>/)[1];
const grab=name=>{const i=ui.indexOf('function '+name+'(');let j=ui.indexOf('\nfunction ',i+5);return ui.slice(i,j)};
let data=E.sample();
eval(grab('exitConds')+grab('entryConds')+grab('universe')+grab('toRules'));
const robos=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
const out={data,results:[]};
for(const t of robos){const s0=data.dates.findIndex(d=>d.slice(0,4)===t.from);let e0=data.dates.length-1;if(t.to){for(let i=e0;i>=0;i--)if(data.dates[i].slice(0,4)===t.to){e0=i;break}}
  const st={...toRules(t.robo,s0),initial:t.initial,monthly:t.monthly};const r=E.backtest(st,data,s0,e0);
  out.results.push({name:t.name,rules:st,trades:r.trades,final:r.series.at(-1).v,fees:r.fees})}
process.stdout.write(JSON.stringify(out));
