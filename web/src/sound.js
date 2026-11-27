// Three short original room soundscapes. The visitor's button gesture unlocks Web Audio.
export class RoomSound {
  constructor(){this.enabled=false;this.room=0;this.beat=0;}
  async toggle(room){
    if(this.enabled){this.stop();return false;}
    this.context??=new AudioContext();await this.context.resume();this.enabled=true;this.enter(room);return true;
  }
  enter(room){
    this.room=room;if(!this.enabled)return;
    this.clear();const ctx=this.context;this.bus=ctx.createGain();this.bus.gain.value=.34;this.bus.connect(ctx.destination);this.beat=0;
    const notes=[[146.83,220,329.63,293.66],[261.63,392,523.25,440],[110,164.81,146.83,220]][room];
    const play=()=>{if(!this.enabled)return;const hz=notes[this.beat++%4];
      for(const [multiple,amp,decay] of [[1,.12,2.2],[2.01,.035,1.35],[room===1?3.74:3,.018,.95]]){
        const osc=ctx.createOscillator(),gain=ctx.createGain(),now=ctx.currentTime;osc.type='sine';osc.frequency.value=hz*multiple;
        gain.gain.setValueAtTime(.0001,now);gain.gain.exponentialRampToValueAtTime(amp,now+.035);gain.gain.exponentialRampToValueAtTime(.0001,now+decay);
        osc.connect(gain);gain.connect(this.bus);osc.onended=()=>{osc.disconnect();gain.disconnect();};osc.start(now);osc.stop(now+decay+.02);
      }
    };
    play();this.timer=setInterval(play,[3100,2700,3700][room]);
  }
  clear(){clearInterval(this.timer);if(!this.bus)return;const old=this.bus;old.gain.setTargetAtTime(.0001,this.context.currentTime,.055);setTimeout(()=>old.disconnect(),420);this.bus=null;}
  stop(){this.enabled=false;this.clear();}
}
