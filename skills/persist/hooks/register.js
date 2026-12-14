let busy = false
export function register(on) {
  on("command.run", {command:"persist"}, async ($,e) => {
    if (!["sdk","composer","bridge"].includes(e.origin?.kind)) return {text:"請直接輸入 /persist 加任務。"}
    let task=e.args.trim()
    if (!task || /^(?:help|--help|\?)$/i.test(task)) return {text:"一般用 /persist 任務。研究用 /persist research-loop 任務。只在開頭打一次斜線。額度參數 --weekly N 和 --5h N 放在 persist 後面，單位是最多新增的百分點。用 /goal 查狀態，/goal clear 解除目標。"}
    if (/^(?:clear|off|stop|cancel|reset|none|status|pause)$/i.test(task)) return {text:"請用 /goal 查看，/goal clear 解除目前目標。"}
    if (busy) return {text:"已有啟動要求，請用 /goal 查看。"}
    busy=true
    try {
      const limits=[]
      while (/^--/.test(task)) {
        const hit=/^--(weekly|5h)(?:=|\s+)(\d+(?:\.\d+)?)\s+/i.exec(task)
        if(!hit || !(+hit[2]>0 && +hit[2]<=100)) {busy=false;return {text:"請用 --weekly 2 或 --5h 5，後面加任務。未啟動。"}}
        const kind=hit[1].toLowerCase()==="weekly"?"seven_day":"five_hour"
        const window=(await $.session.usage()).rateLimits.find(w=>w.kind===kind)
        if(!window || !window.resetsAt || !Number.isFinite(window.percentUsed) || window.percentUsed>=100) {
          busy=false
          return {text:"沒有可用的 Claude "+kind+" 額度讀值，未啟動。請先查看 /usage。"}
        }
        limits.push(kind+" Claude usage from "+window.percentUsed+"% used. Stop by "+Math.min(100,+(window.percentUsed+(+hit[2])).toFixed(3))+"% used or "+window.resetsAt+", whichever comes first. Check before costly steps. If monitoring is unavailable, stop and report.")
        task=task.slice(hit[0].length).trim()
      }
      const research=/^[/\$]?research-loop(?:\s+|$)/i.exec(task)
      if(research)task=task.slice(research[0].length).trim()
      if(!task || /^(?:clear|off|stop|cancel|reset|none|status|pause)$/i.test(task)){busy=false; return {text:"請補上要完成的任務，未啟動。"}}
      const condition=[task, research?"Use the research-loop skill. Test competing hypotheses against evidence and keep the best reproducible result.":"",
        "Verify the requested outcome. Respect the user's scope, permissions and earliest stop condition. At a stop, preserve progress, report unfinished work and end this run. Use only Claude limits for any usage budget.",...limits].filter(Boolean).join("\n")
      if(condition.length>4000){busy=false;return {text:"任務超過 Claude Goal 長度上限，請縮短。未啟動。"}}
      $.clock.after(15,async()=>{
        try {
          const info=await $.command.run({command:"goal"})
          if(!/^No goal set\b/i.test((info.text||"").trim())){
            $.ui.log("保留既有目標。若要替換，先用 /goal 查看，再自行 /goal clear。")
            return
          }
          await $.command.run({command:"goal",args:condition})
        } catch(err) { $.ui.log("無法確認啟動。請用 /goal 查看。"+String(err).slice(0,150)) }
        finally { busy=false }
      })
      return {text:"正在核對既有目標。以接著出現的 Goal set 或 /goal active 為準。"}
    } catch(err) {
      busy=false
      return {text:"讀取 Claude 狀態失敗，未啟動。請用 /goal 查看。"}
    }
  })
}
