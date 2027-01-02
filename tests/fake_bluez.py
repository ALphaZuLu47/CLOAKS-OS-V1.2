"""A stand-in for BlueZ on a private bus. It behaves as a JBL Charge 5 does: an app beacon (random address, no class) and a
sound side that is only heard by a Classic ("bredr") search, both called "JBL Charge 5"."""
import asyncio, sys
from dbus_fast.aio import MessageBus
from dbus_fast import Message, MessageType, Variant as V, BusType, NameFlag
LE='/org/bluez/hci0/dev_55_AA_BB_CC_DD_5F'; AU='/org/bluez/hci0/dev_90_AA_BB_CC_DD_35'; KB='/org/bluez/hci0/dev_AA_00_00_00_00_01'; NO='/org/bluez/hci0/dev_5E_11_22_33_44_55'
T={LE:dict(Address='55:AA:BB:CC:DD:5F',AddressType='random',Name='JBL Charge 5',Alias='JBL Charge 5',RSSI=-67,UUIDs=['0000fddf-0000-1000-8000-00805f9b34fb']),
 AU:dict(Address='90:AA:BB:CC:DD:35',AddressType='public',Name='JBL Charge 5',Alias='JBL Charge 5',RSSI=-69,Class=2360340,Icon='audio-card',UUIDs=['0000110b-0000-1000-8000-00805f9b34fb','0000110e-0000-1000-8000-00805f9b34fb']),
 KB:dict(Address='AA:00:00:00:00:01',AddressType='public',Name='Old keyboard',Alias='Old keyboard',RSSI=-50,Class=1344,Icon='input-keyboard',UUIDs=['00001124-0000-1000-8000-00805f9b34fb']),
 NO:dict(Address='5E:11:22:33:44:55',AddressType='random',Alias='5E-11-22-33-44-55',RSSI=-77,UUIDs=[])}
SIG=dict(Address='s',AddressType='s',Name='s',Alias='s',RSSI='n',Class='u',Icon='s',UUIDs='as',Paired='b',Connected='b',Trusted='b')
seen={}; filt='auto'; disc=False; agent=None; log=[]; fails={'pair':int(sys.argv[1]) if len(sys.argv)>1 else 0}
async def main():
    bus=await MessageBus(bus_type=BusType.SYSTEM).connect(); await bus.request_name('org.bluez')
    def objs():
        o={'/org/bluez':{'org.bluez.AgentManager1':{}},'/org/bluez/hci0':{'org.bluez.Adapter1':{'Address':V('s','00:11:22:33:44:55'),'Powered':V('b',True)}}}
        for p,d in seen.items():
            o[p]={'org.bluez.Device1':{k:V(SIG[k],v) for k,v in {'Paired':False,'Connected':False,**d}.items()}}
            if d.get('Connected'): o[p]['org.bluez.Battery1']={'Percentage':V('y',80)}
        return o
    async def ask(sender,member,sig,body):
        return await bus.call(Message(destination=sender,path=agent[1],interface='org.bluez.Agent1',member=member,signature=sig,body=body))
    async def pair(m):
        global seen
        ok=lambda:bus.send(Message.new_method_return(m)); no=lambda n,t:bus.send(Message.new_error(m,'org.bluez.Error.'+n,t))
        if not agent: return no('AuthenticationFailed','no agent')
        if disc: return no('Failed','searching')
        if m.path==LE: await asyncio.sleep(.3); return no('AuthenticationFailed','Authentication Failed')
        if fails['pair']>0: fails['pair']-=1; return no('ConnectionAttemptFailed','Page Timeout')
        if m.path==KB: await ask(agent[0],'DisplayPasskey','ouq',[KB,42,0]); await asyncio.sleep(.5)
        else:
            r=await ask(agent[0],'AuthorizeService','os',['/org/bluez/hci0/dev_EE','x']); log.append('stranger '+str(r.message_type))
            r=await ask(agent[0],'RequestConfirmation','ou',[m.path,123456]); log.append('confirm '+str(r.message_type))
        seen[m.path]['Paired']=True; ok()
    def on(m):
        global filt,disc,agent
        if m.message_type!=MessageType.METHOD_CALL or m.interface=='org.freedesktop.DBus.Introspectable': return
        log.append(f'{m.member} {m.path.rsplit("/",1)[1]} {filt if m.member=="StartDiscovery" else ""}'); print(log[-1],flush=True)
        R=lambda s='',b=[]:Message.new_method_return(m,s,b)
        if m.member=='GetManagedObjects': log.pop(); return R('a{oa{sa{sv}}}',[objs()])
        if m.member=='SetDiscoveryFilter': filt=m.body[0]['Transport'].value; return R()
        if m.member=='StartDiscovery':
            disc=True
            async def hear():
                await asyncio.sleep(.4)
                for p in ([AU,KB] if filt=='bredr' else [LE,NO]): seen.setdefault(p,dict(T[p]))
            asyncio.ensure_future(hear()); return R()
        if m.member=='StopDiscovery': disc=False; return R()
        if m.member=='Set': seen.get(m.path,{})[m.body[1]]=m.body[2].value; return R()
        if m.member=='RegisterAgent': agent=(m.sender,m.body[0]); return R()
        if m.member=='UnregisterAgent': agent=None; return R()
        if m.member=='RemoveDevice': seen.pop(m.body[0],None); return R()
        if m.path not in seen: return Message.new_error(m,'org.freedesktop.DBus.Error.UnknownObject','gone')
        if m.member=='Pair': asyncio.ensure_future(pair(m)); return True
        if m.member=='Connect': seen[m.path]['Connected']=True; return R()
        if m.member=='Disconnect': seen[m.path]['Connected']=False; return R()
    bus.add_message_handler(on); print('ready',flush=True); await asyncio.Event().wait()
asyncio.run(main())
