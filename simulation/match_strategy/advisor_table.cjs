// Extract complete, fresh boards from the exact portable UI logic. A symbol is
// 0 for unavailable / unknown, 1 for neutral, 2 for confirmed opponent score.
// No looking ahead. The slower arm, bad grips etc. are simulated by Python.
const fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const file=path.resolve(__dirname,"../../tools/health_monitor/opponent.html");
const html=fs.readFileSync(file,"utf8");
const core=html.split("// BEGIN ADVISOR")[1].split("// END ADVISOR")[0];
const kinds=html.match(/const kinds=(\[.*?\]);/)[1];
const {observations,suggest}=vm.runInNewContext("const kinds="+kinds+";"+core+"\n({observations,suggest})");
const rules=["advisor","place_only","lift80","short","fixed","no_clock"];
const intent=process.argv.includes("--intent");
if(intent)rules.push("penalty","exclude");
const table={};
for(const name of rules)table[name]=Array.from({length:5},()=>[]);
for(let gate=0;gate<=4;gate++){
  for(let board=0;board<81;board++){
    const st=observations([]);
    st.setup.credits=1;st.setup.place=gate;
    for(let i=0;i<4;i++){
      const l=st.lanes[i],symbol=Math.floor(board/(3**i))%3;
      l.phase=symbol?"退出":"不明";l.at=500;l.front=symbol;
    }
    const rows=Object.fromEntries(rules.map(rule=>[rule,""]));
    const all=suggest(st,1000).ranked;
    for(let sec=0;sec<=180;sec++){
      st.setup.seconds=sec;
      const r=suggest(st,1000).ranked;
      if(r.some(c=>c.check))throw Error("this study only covers confirmed candidates");
      rows.advisor+=r[0]?.id||0;
      if(intent){
        // Only deprioritizing the current leader can change the winner.
        const v=suggest({...st,intent:{lane:r[0]?.id||0,at:900}},1000).ranked;
        rows.penalty+=v[0]?.id||0;
        rows.exclude+=r[1]?.id||0;
      }
      rows.place_only+=r.find(c=>c.tier===0)?.id||0;
      rows.lift80+=r.find(c=>c.tier<2)?.id||0;
      rows.short+=[...r].sort((a,b)=>a.tier-b.tier||a.seconds-b.seconds||a.order-b.order)[0]?.id||0;
      rows.fixed+=[...r].sort((a,b)=>a.tier-b.tier||a.order-b.order)[0]?.id||0;
      rows.no_clock+=sec>0?(all[0]?.id||0):0;
    }
    for(const rule of rules)table[rule][gate].push(rows[rule]);
  }
}
process.stdout.write(JSON.stringify(table));
