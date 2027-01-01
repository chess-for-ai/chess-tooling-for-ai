"""The player's progress in Hold the win and Find the mate: kept in the browser, kept by the host when the browser forgets, and said plainly when nobody keeps it.
usage: test_progress.py [folder]      build both apps first. needs: pip install playwright"""
import json,pathlib,subprocess,sys,time
from playwright.sync_api import sync_playwright
C=sys.argv[1] if len(sys.argv)>1 else str(pathlib.Path(__file__).resolve().parent.parent); bad=0
def ok(n,c,x=''):
    global bad; bad+=not c; print('ok  ' if c else 'FAIL',n,x if not c else '')
apps={'hold-the-win':'hold-the-win-v1','find-the-mate':'find-the-mate-v1'}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for i,(a,key) in enumerate(apps.items()):
        port=8190+i; s=subprocess.Popen([sys.executable,'-m','http.server',str(port),'-d',f'{C}/apps/{a}/site'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); time.sleep(1); here='127.0.0.1'; u=f'http://{here}:{port}/'
        def page(store=None,block=False):
            c=b.new_context(viewport={'width':390,'height':844}); c.route('**/fonts.g*/**',lambda r:r.abort()); g=c.new_page(); g.errs=[]; g.on('pageerror',lambda e:g.errs.append(str(e)))
            if block: c.add_init_script("Object.defineProperty(window,'localStorage',{get(){throw Error('no')}})")
            if store is not None: c.expose_function('pySave',lambda x,t:store.__setitem__(x,t)); c.expose_function('pyLoad',lambda x:store.get(x)); c.add_init_script("window.progressStore={load:a=>pyLoad(a),save:(a,t)=>pySave(a,t)}")
            g.goto(u); g.wait_for_function("!/^Loading/.test(document.querySelector('#say').innerText)"); return g
        g=page(); ok(a+': starts straight away the first time','Welcome' not in g.inner_text('#say'))
        seeds={g.evaluate(f"JSON.parse(localStorage.getItem('{key}')).seed")}; 
        for _ in range(3): h=page(); seeds.add(h.evaluate(f"JSON.parse(localStorage.getItem('{key}')).seed")); h.context.close()
        ok(a+': a different order for each new start',len(seeds)==4,seeds)
        ids=lambda g:g.evaluate(f"JSON.parse(localStorage.getItem('{key}'))")
        at=ids(g)['at']; g.evaluate("([k,at])=>{const s=JSON.parse(localStorage.getItem(k));s.done[at]='h';localStorage.setItem(k,JSON.stringify(s))}",[key,at]); g.reload(); g.wait_for_selector('text=Carry on')
        ok(a+': offers to carry on','1 of' in g.inner_text('#say')); g.click('text=Carry on'); ok(a+': goes to one not tried yet',ids(g)['at']!=at and ids(g)['done']=={at:'h'}); seed=ids(g)['seed']
        g.reload(); g.click('button:has-text("Start again")'); ok(a+': start again clears and shuffles',ids(g)['done']=={} and ids(g)['seed']!=seed); ok(a+': no errors',not g.errs,g.errs); g.context.close()
        # the host keeps it, and the browser forgets
        st={}; g=page(st); g.wait_for_timeout(500); ok(a+': the host gets it',a in st); z=json.loads(st[a]); z['done'][z['at']]='h'; z['t']+=10; st[a]=json.dumps(z); g.context.close(); g=page(st); ok(a+': back from the host in a new browser','Welcome' in g.inner_text('#say')); ok(a+': and nothing is said about losing it',not g.is_visible('#lost')); g.context.close()
        # the host's copy can't be read when the page opens: it must not be replaced by an empty one
        for how,wait in (('fails',3000),('is slow',11000)):
            st[a]=json.dumps(z); c=b.new_context(viewport={'width':390,'height':844}); c.route('**/fonts.g*/**',lambda r:r.abort()); g=c.new_page(); c.expose_function('pySave',lambda x,t:st.__setitem__(x,t)); c.expose_function('pyLoad',lambda x:st.get(x))
            c.add_init_script("let n=0;window.progressStore={load:async a=>{if(!n++)"+("throw Error('no')" if how=='fails' else "await new Promise(r=>setTimeout(r,9000))")+";return pyLoad(a)},save:(a,t)=>pySave(a,t)}"); g.goto(u); g.wait_for_selector('#board button'); g.click('#skip'); g.wait_for_timeout(wait)
            ok(f"{a}: when the host {how} at first, its copy is kept and joined",z['at'] in json.loads(st[a])['done'] and '1' in g.inner_text('#count'),[st[a][:200],g.inner_text('#count')]); c.close()
        g=page({},block=True); g.wait_for_timeout(500); ok(a+': host only is fine too',not g.is_visible('#lost')); g.context.close()
        g=page(block=True); g.wait_for_timeout(500); ok(a+': says so when nothing can be saved',g.is_visible('#lost')); ok(a+': still works',g.locator('#board button').count()==64 and not g.errs,g.errs); g.context.close(); s.kill()
print(bad,'failed'); sys.exit(bad>0)
