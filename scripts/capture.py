"""Headless Firefox visual checks. No desktop APIs or existing profiles."""
import io
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from PIL import Image
from selenium import webdriver
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[1]
REFS = ROOT / 'docs/comparison'
# Screenshots and comparisons go to CAPTURE_OUT when set (CI uploads them as
# artifacts); reference images are always read from the repo.
OUT = Path(os.environ['CAPTURE_OUT']) if os.getenv('CAPTURE_OUT') else REFS
OUT.mkdir(parents=True, exist_ok=True)
DRIVER = os.getenv('GECKODRIVER') or shutil.which('geckodriver')
if not DRIVER:
    raise SystemExit('Set GECKODRIVER or add geckodriver to PATH')


def start(frame, folder):
    options = webdriver.FirefoxOptions()
    options.binary_location = os.getenv('FIREFOX', '/Applications/Firefox.app/Contents/MacOS/firefox')
    options.add_argument('-headless')
    options.add_argument('-no-remote')
    if frame:
        shutil.copytree(ROOT / 'profile/chrome', Path(folder) / 'chrome')
    options.profile = folder
    options.set_preference('toolkit.legacyUserProfileCustomizations.stylesheets', frame)
    options.set_preference('browser.toolbars.bookmarks.visibility', 'never')
    options.set_preference('browser.newtabpage.enabled', True)
    options.set_preference('layout.css.devPixelsPerPx', '1.0')
    options.set_preference('browser.shell.checkDefaultBrowser', False)
    options.set_preference('browser.startup.page', 0)
    options.set_preference('ui.prefersReducedMotion', 1)
    options.set_preference('ui.systemUsesDarkTheme', int(frame))
    return webdriver.Firefox(options=options, service=Service(DRIVER, service_args=['--allow-system-access']))


def chrome(d, script, *args):
    with d.context('chrome'):
        return d.execute_script(script, *args)


def settle(d):
    d.execute_async_script('''const done=arguments[0]; document.fonts.ready.then(()=>
        requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))''')


def geometry(d):
    return chrome(d, '''return Object.fromEntries(['#navigator-toolbox','#TabsToolbar','.titlebar-buttonbox-container',
      '.tabbrowser-tab','.tab-background','.tab-close-button','#tabs-newtab-button','#new-tab-button','#nav-bar',
      '#urlbar-container','#urlbar','.urlbar-input-container','#urlbar-input','#PersonalToolbar','#browser',
      '#tabbrowser-tabbox','#tabbrowser-tabpanels'].map(s=>{let e=document.querySelector(s);
      if(!e)return [s,null];let {x,y,width,height}=e.getBoundingClientRect();return [s,[x,y,width,height].map(Math.round)]}))''')


def pair(name, image):
    ref = Image.open(REFS / f'reference-{name}.png').convert('RGB')
    image = image.convert('RGB')
    image.save(OUT / f'{name}-glass.png')
    comparison = Image.new('RGB', (image.width * 2 + 12, image.height), '#2F3749')
    comparison.paste(ref.resize(image.size, Image.Resampling.LANCZOS))
    comparison.paste(image, (image.width + 12, 0))
    comparison.save(OUT / f'{name}-glass-comparison.png')
    print(name, image.size)


def check_wallpaper(d, wait):
    from selenium.webdriver.common.keys import Keys

    def element(name):
        return d.find_element('id', name)

    def preview():
        return d.execute_script('''const image=document.querySelector('#wallpaper');
            return [image.naturalWidth, getComputedStyle(image).opacity,
              getComputedStyle(image).filter, document.body.classList.contains('custom-wallpaper')];''')

    def status(message):
        wait.until(lambda _: element('wallpaper-status').text == message)

    def snapshot(name):
        with d.context('chrome'):
            settle(d)
            d.get_screenshot_as_file(str(OUT / name))

    assert preview() == [1600, '0.7', 'blur(6px)', False], preview()
    first = d.current_window_handle
    before = set(d.window_handles)
    chrome(d, 'window.BrowserCommands.openTab()')
    wait.until(lambda w: set(w.window_handles) - before)
    d.switch_to.window(next(iter(set(d.window_handles) - before)))
    wait.until(lambda w: w.execute_script("return document.getElementById('choose')?.disabled===false"))
    element('appearance').click()
    snapshot('wallpaper-settings.png')
    with TemporaryDirectory() as folder:
        sample = Path(folder) / 'sample.png'
        sample.write_bytes(b'not a PNG')
        element('photo').send_keys(str(sample))
        status('Could not read this image. Try another file.')
        assert not preview()[3]
        Image.new('RGB', (3600, 900), '#ffc169').save(sample)
        element('photo').send_keys(str(sample))
        status('Wallpaper saved')
        wait.until(lambda _: preview() == [3200, '0.7', 'blur(6px)', True])
    element('opacity').send_keys(Keys.HOME)
    status('Saved')
    assert preview()[1] == '0'
    element('opacity').send_keys(Keys.END)
    element('blur').send_keys(Keys.HOME)
    wait.until(lambda _: preview()[1:3] == ['1', 'blur(0px)'])
    d.refresh()
    wait.until(lambda w: w.execute_script("return document.querySelector('#wallpaper')?.naturalWidth===3200"))
    assert preview() == [3200, '1', 'blur(0px)', True], preview()
    d.close()
    d.switch_to.window(first)
    wait.until(lambda _: preview() == [3200, '1', 'blur(0px)', True])
    element('appearance').click()
    element('restore').click()
    status('Titan restored')
    wait.until(lambda _: preview() == [1600, '0.7', 'blur(6px)', False])
    element('wallpaper-panel').find_element('css selector', 'header button').send_keys(Keys.ESCAPE)
    wait.until(lambda _: not element('wallpaper-panel').is_displayed())
    assert len(d.find_elements('css selector', '#shortcuts-grid a')) == 6
    print('wallpaper: invalid input, resize, opacity, blur, reload, cross-tab, reset and Escape passed')


def check_calendar(d, wait):
    from selenium.webdriver.common.keys import Keys
    def element(name):
        return d.find_element('id', name)
    # Default unlinked state.
    wait.until(lambda _: element('agenda-label').is_displayed())
    assert 'NO CALENDAR LINKED' in element('agenda').text
    assert element('calendar-trigger').text == 'CONNECT'
    # Inject cache relative to now: now / allday / next / later / tomorrow.
    d.execute_script('''const now=Date.now(), startOfToday=new Date(now);
        startOfToday.setHours(0,0,0,0);
        const endOfToday=startOfToday.getTime()+86400000;
        const nextStart=Math.min(now+3600000,endOfToday-30000);
        const ev=(title,sm,em,allDay,url)=>({uid:title,title,startMs:sm,endMs:em,allDay,location:'',url,calName:'Test Cal',feedId:'cal1'});
        browser.storage.local.set({
          calendarFeeds:[{id:'cal1',name:'Test Cal',url:'https://calendar.example.test/secret/basic.ics',enabled:true}],
          calendarSettings:{horizonDays:7,maxEvents:8,timeFormat:'24h',hideWhenUnlinked:false},
          calendarCache:{version:1,updatedAt:now,dayKey:'',feeds:{cal1:{fetchedAt:now,etag:null,lastModified:null,calName:'Test Cal',error:null,events:[
            ev('Now Event',now-3600000,now+3600000,false,'https://meet.example.test/x'),
            ev('All Day Event',startOfToday.getTime(),endOfToday,true,null),
            ev('Next Event',nextStart,nextStart+3600000,false,null),
            ev('Tomorrow Event',endOfToday+3600000,endOfToday+7200000,false,null)
          ]}}}
        });''')
    wait.until(lambda _: 'NOW EVENT' in element('agenda').text)
    classes = d.execute_script("return [...document.querySelectorAll('#agenda .agenda-item')].map(r=>r.querySelector('.pill').className)")
    assert classes == ['pill pill-now', 'pill pill-allday', 'pill pill-next', 'pill pill-later'], classes
    assert d.execute_script("return document.querySelector('#agenda .agenda-item a')?.href") == 'https://meet.example.test/x'
    assert 'TOMORROW' in element('agenda').text
    assert element('calendar-trigger').text == 'CALENDARS'
    # Popover opens, invalid URL reports, Escape dismisses.
    element('calendar-trigger').click()
    wait.until(lambda _: element('calendar-panel').is_displayed())
    # Popover sits next to the Agenda trigger, not across the screen.
    assert d.execute_script('''const t=document.getElementById('calendar-trigger').getBoundingClientRect(),
        p=document.getElementById('calendar-panel').getBoundingClientRect();
        return [p.right <= t.right + 2, p.top >= t.bottom - 2, p.left >= 0, p.right <= innerWidth]''') == [True, True, True, True]
    element('calendar-url').send_keys('http://calendar.example.test/a.ics')
    element('calendar-add-form').submit()
    wait.until(lambda _: 'HTTPS' in d.execute_script("return document.getElementById('calendar-status').textContent"))
    element('calendar-panel').find_element('css selector', 'header button').send_keys(Keys.ESCAPE)
    wait.until(lambda _: not element('calendar-panel').is_displayed())
    # One click opens, the next closes.
    element('calendar-trigger').click()
    wait.until(lambda _: element('calendar-panel').is_displayed())
    element('calendar-trigger').click()
    wait.until(lambda _: not element('calendar-panel').is_displayed())
    # Apple Calendar section (macOS only) is visible, merges events, and lets
    # us pick which macOS calendars appear in the Agenda.
    assert d.execute_async_script('const done=arguments[0]; browser.runtime.getPlatformInfo().then(p=>done(p.os))') == 'mac'
    d.execute_script('''const now=Date.now(), d=new Date(now);
        const startOfToday=new Date(now); startOfToday.setHours(0,0,0,0);
        const endOfToday=startOfToday.getTime()+86400000;
        const dayKey=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
        browser.storage.local.set({appleCalendar:{enabled:true,selectedIds:null,
          calendars:[{id:'acal1',title:'Personal',source:'iCloud',color:'#70778F'},
                     {id:'acal2',title:'Work',source:'Google',color:'#2A7193'}],
          fetchedAt:now,dayKey,error:null,errorCode:null,
          events:[
            {uid:'ae1',title:'Apple Event',startMs:endOfToday+7200000,endMs:endOfToday+10800000,
              allDay:false,location:'',url:null,calName:'Personal',calendarId:'acal1',feedId:'apple:acal1'},
            {uid:'ae2',title:'Work Event',startMs:endOfToday+10800000,endMs:endOfToday+14400000,
              allDay:false,location:'',url:null,calName:'Work',calendarId:'acal2',feedId:'apple:acal2'}
          ]}});''')
    wait.until(lambda _: 'APPLE EVENT' in element('agenda').text and 'WORK EVENT' in element('agenda').text)
    element('calendar-trigger').click()
    wait.until(lambda _: element('apple-calendar-section').is_displayed())
    assert 'CONNECTED' in element('apple-calendar-section').text.upper()
    # The popover links to Preferences instead of listing every calendar.
    assert not d.find_elements('css selector', '#apple-calendar-section .apple-calendar-list input[type=checkbox]')
    assert d.execute_script("return [...document.querySelectorAll('#apple-calendar-section button')].some(b=>b.textContent.includes('Choose calendars'))")
    element('calendar-panel').find_element('css selector', 'header button').send_keys(Keys.ESCAPE)
    wait.until(lambda _: not element('calendar-panel').is_displayed())
    # No horizontal overflow at narrow and wide widths.
    for width in (560, 1280):
        d.set_window_size(width + 120, 820)
        wait.until(lambda _: d.execute_script('return innerWidth') == width)
        settle(d)
        sw, cw = d.execute_script('return [document.documentElement.scrollWidth, document.documentElement.clientWidth]')
        assert sw == cw, (width, sw, cw)
    # Options page calendar controls; the Apple calendar picker lives here.
    d.get(d.current_url.replace('newtab.html', 'options.html'))
    wait.until(lambda _: d.execute_script("return document.querySelector('#calendar-horizon')?.value") == '7')
    wait.until(lambda _: d.execute_script("return !document.getElementById('apple-calendar-section').hidden && document.getElementById('apple-calendar-section').textContent.includes('Personal')"))
    boxes = d.find_elements('css selector', '#apple-calendar-section .apple-calendar-list input[type=checkbox]')
    assert len(boxes) == 2, len(boxes)
    boxes[0].click()  # hide Personal
    wait.until(lambda _: d.execute_async_script('''const done=arguments[0];
        browser.storage.local.get('appleCalendar').then(s=>done(JSON.stringify(s.appleCalendar?.selectedIds)))''') == '["acal2"]')
    d.get(d.current_url.replace('options.html', 'newtab.html'))
    wait.until(lambda _: 'WORK EVENT' in element('agenda').text and 'APPLE EVENT' not in element('agenda').text)
    d.execute_script("browser.storage.local.remove(['calendarFeeds','calendarSettings','calendarCache','appleCalendar'])")
    d.refresh()
    wait.until(lambda _: 'NO CALENDAR LINKED' in element('agenda').text)
    d.set_window_size(1040, 820)
    print('calendar: unlinked, injected now/allday/next/later, popover validation, Escape, overflow, Apple section, options, reset passed')


def check_vertical(d, wait):
    """Vertical tabs in the same session: no restart, same window."""
    from selenium.webdriver.common.action_chains import ActionChains

    def v(script, *args):
        return chrome(d, script, *args)

    def settle_chrome():
        with d.context('chrome'):
            settle(d)

    def rect(selector):
        return v("const e=document.querySelector(arguments[0]); if(!e) return null;"
                 "const r=e.getBoundingClientRect(); return [r.x,r.y,r.width,r.height].map(Math.round)", selector)

    def set_vertical(value):
        v("Services.prefs.setBoolPref('sidebar.verticalTabs', arguments[0])", value)
        want = 'vertical' if value else 'horizontal'
        wait.until(lambda _: v("return document.getElementById('tabbrowser-tabs')?.getAttribute('orient')") == want)
        settle_chrome()

    def set_visibility(value):
        v("Services.prefs.setStringPref('sidebar.visibility', arguments[0])", value)
        wait.until(lambda _: v("return Services.prefs.getStringPref('sidebar.visibility')") == value)
        settle_chrome()

    def expanded():
        return v("return document.getElementById('tabbrowser-tabs').hasAttribute('expanded')")

    def toggle_launcher():
        before = expanded()
        v("return window.SidebarController.handleToolbarButtonClick()")
        wait.until(lambda w: expanded() != before)
        settle_chrome()
        return expanded()

    def screenshot(name):
        with d.context('chrome'):
            settle(d)
            d.get_screenshot_as_file(str(OUT / name))
        return Image.open(OUT / name).convert('RGB')

    def launcher_right():
        r = rect('#sidebar-container')
        return r[0] + r[2]

    d.set_window_size(1040, 820)
    settle_chrome()
    defaults = v("const t=document.querySelector('.tabbrowser-tab'); const c=getComputedStyle(t);"
                 "return [c.transform,c.transition,c.transitionProperty,c.transitionDuration]")

    set_vertical(True)
    set_visibility('always-show')
    if not expanded():
        toggle_launcher()
    wait.until(lambda _: v("return document.getElementById('sidebar-container').getBoundingClientRect().width") > 200)

    frame = {s: rect(s) for s in ('#nav-bar', '#nav-bar .titlebar-buttonbox-container', '#sidebar-container',
                                 '#tabbrowser-tabbox', '#browser')}
    print('vertical frame', frame)
    assert frame['#nav-bar'] == [96, 32, 920, 32], frame
    assert frame['#browser'] == [96, 76, 920, 704], frame
    assert frame['#sidebar-container'][:2] == [96, 76], frame
    assert frame['#tabbrowser-tabbox'][0] == launcher_right(), frame
    assert frame['#nav-bar .titlebar-buttonbox-container'][:2] == [0, 6], frame
    # The urlbar end cap is in the shared rules, so it closes the field here too.
    assert v("""const bar=document.querySelector('.urlbar-input-container');
        const cap=getComputedStyle(bar,'::after'); const b=bar.getBoundingClientRect();
        return cap.content === '"" / ""' && cap.backgroundColor === 'rgb(42, 113, 147)' &&
          cap.borderRadius === '0px 16px 16px 0px' &&
          document.elementFromPoint(b.right-8,b.top+16)===bar"""), 'vertical urlbar end cap missing'

    image = screenshot('vertical-expanded-glass.png')
    assert image.size == (1040, 820), image.size
    for y in (12, 807):
        assert image.getpixel((8, y))[:3] == (82, 89, 110), f'vertical elbow at {y}'
    assert image.getpixel((30, 200))[:3] == (28, 60, 85), 'vertical rail not painted'
    selected = v("const b=document.querySelector('#tabbrowser-arrowscrollbox .tabbrowser-tab[selected] .tab-background').getBoundingClientRect();"
                 "return [b.x+b.width/2, b.y+b.height/2]")
    assert image.getpixel((round(selected[0]), round(selected[1])))[:3] == (255, 151, 123), selected

    # All three visibility modes, then expanded/collapsed through Firefox's own toggle.
    for value in ('always-show', 'hide-sidebar', 'expand-on-hover'):
        set_visibility(value)
        if value == 'always-show':
            assert v("return !document.getElementById('sidebar-container').hidden")
        elif value == 'hide-sidebar':
            assert v("return Services.prefs.getStringPref('sidebar.visibility')") == value
        else:
            wait.until(lambda _: v("return document.documentElement.hasAttribute('sidebar-expand-on-hover')"))
            assert rect('#sidebar-container')[2] < 100, 'expand-on-hover should start collapsed'
            assert v("return getComputedStyle(document.getElementById('sidebar-container')).backgroundColor") == 'rgb(23, 27, 36)'
    set_visibility('always-show')
    if not expanded():
        toggle_launcher()
    assert toggle_launcher() is False
    wait.until(lambda w: rect('#sidebar-container')[2] < 100)
    print('vertical collapsed', rect('#sidebar-container'))
    screenshot('vertical-collapsed-glass.png')
    assert toggle_launcher() is True

    # Hover keeps the native tooltip and paints the core pill.
    with d.context('chrome'):
        idle = d.find_elements('css selector', '#tabbrowser-arrowscrollbox .tabbrowser-tab:not([selected])')
        ActionChains(d).move_to_element(idle[0]).perform()
        settle(d)
    wait.until(lambda _: v("return getComputedStyle(document.querySelector('#tabbrowser-arrowscrollbox .tabbrowser-tab:not([selected]) .tab-background')).backgroundColor") == 'rgb(112, 119, 143)')
    screenshot('vertical-hover-glass.png')

    # Pinned tabs: 28px chips, five-across grid when expanded, one column collapsed.
    v("window.BrowserCommands.openTab(); window.BrowserCommands.openTab();")
    wait.until(lambda _: v("return gBrowser.tabs.length") >= 3)
    wait.until(lambda _: v("return [...gBrowser.tabs].every(t=>t.hasAttribute('fadein'))"))
    v("gBrowser.pinTab(gBrowser.tabs[1]); gBrowser.pinTab(gBrowser.tabs[2])")
    wait.until(lambda _: v("return document.querySelectorAll('#pinned-tabs-container .tabbrowser-tab').length") == 2)
    chips = v("return [...document.querySelectorAll('#pinned-tabs-container .tabbrowser-tab')].map(t=>{"
              "const b=t.querySelector('.tab-background').getBoundingClientRect(); return [Math.round(b.width),Math.round(b.height),Math.round(b.right)]})")
    assert all(height == 28 for width, height, right in chips), chips
    # Pinned chips stop where regular pills stop, clear of the edge bar.
    assert all(right <= launcher_right() - 6 for width, height, right in chips), (chips, launcher_right())
    grid = v("const pc=document.getElementById('pinned-tabs-container');"
             "const iw=pc.shadowRoot.querySelector('[part=items-wrapper]');"
             "return getComputedStyle(iw).gridTemplateColumns.split(' ').length")
    assert grid == 5, grid
    assert toggle_launcher() is False
    wait.until(lambda _: v("const pc=document.getElementById('pinned-tabs-container');"
                              "const iw=pc.shadowRoot.querySelector('[part=items-wrapper]');"
                              "return getComputedStyle(iw).gridTemplateColumns.split(' ').length") == 1)
    assert toggle_launcher() is True

    # Reorder through Firefox's own API; drag geometry must stay untouched.
    v("const t=gBrowser.tabs[gBrowser.tabs.length-1]; t.dataset.titanTest='moved';"
      "return gBrowser.moveTabTo(t, {tabIndex: 2})")
    wait.until(lambda _: v("return gBrowser.tabs[2].dataset.titanTest") == 'moved')
    assert v("return document.querySelector('#tabbrowser-arrowscrollbox .tabbrowser-tab').dataset.titanTest") == 'moved'
    assert v("return document.querySelector('#tabbrowser-arrowscrollbox .tabbrowser-tab').dataset.titanTest") == 'moved'
    styles = v("return [...document.querySelectorAll('#tabbrowser-arrowscrollbox .tabbrowser-tab')].map(t=>{"
               "const c=getComputedStyle(t); return [c.transform,c.transition,c.transitionProperty,c.transitionDuration]})")
    assert all(style == defaults for style in styles), (defaults, styles)

    # History panel in both launcher states.
    v("window.SidebarController.show('viewHistorySidebar')")
    wait.until(lambda w: rect('#sidebar-box')[2] > 0)
    assert rect('#sidebar-box')[0] >= launcher_right(), (rect('#sidebar-box'), launcher_right())
    assert rect('#sidebar')[2] > 0
    screenshot('vertical-history-glass.png')
    assert toggle_launcher() is False
    wait.until(lambda w: rect('#sidebar-box')[0] >= launcher_right())
    assert toggle_launcher() is True
    v("window.SidebarController.hide()")
    wait.until(lambda _: not v("return window.SidebarController.isOpen"))

    # Reflow at every width, then a short window that drops the rail.
    for width in (560, 700, 860, 1040, 1280, 2560):
        d.set_window_size(width, 820)
        settle_chrome()
        actual = v("return window.innerWidth")
        if actual <= 860:
            assert rect('#browser')[0] == 32 and rect('#nav-bar')[0] == 80, actual
        else:
            assert rect('#browser')[0] == 96 and rect('#nav-bar')[0] == 96, actual
        # Slim centres the buttons on the 22px top band (box y=-3); wide matches horizontal (y=6).
        assert rect('#nav-bar .titlebar-buttonbox-container')[:2] == ([0, -3] if actual <= 860 else [0, 6]), actual
        assert rect('#browser')[2] == actual - rect('#browser')[0] - 24, actual
        assert rect('#tabbrowser-tabbox')[2] > 0, actual
        print('vertical width', width, 'inner', actual, 'page', rect('#tabbrowser-tabbox'))
    d.set_window_size(1040, 484)
    settle_chrome()
    wait.until(lambda _: v("return getComputedStyle(document.body).getPropertyValue('--rail-art').trim()") == 'none')
    assert rect('#browser')[3] == v("return window.innerHeight") - 76 - 40
    d.set_window_size(1040, 820)
    settle_chrome()
    wait.until(lambda _: v("return getComputedStyle(document.body).getPropertyValue('--rail-art').trim()") != 'none')

    # Narrow capture, matching the mock's 640 x 720 collapsed window.
    d.set_window_size(640, 720)
    settle_chrome()
    if expanded():
        toggle_launcher()
    assert rect('#browser')[0] == 32 and rect('#nav-bar')[0] == 80
    screenshot('vertical-narrow-glass.png')
    assert toggle_launcher() is True
    d.set_window_size(1040, 820)
    settle_chrome()

    # Slim-rail option: the same detailed 32px column at a wide window,
    # switched live by titan.slimRail, and back off again.
    v("Services.prefs.setBoolPref('titan.slimRail', true)")
    wait.until(lambda w: rect('#browser')[0] == 32)
    settle_chrome()
    assert rect('#browser') == [32, 76, 984, 704], rect('#browser')
    assert rect('#nav-bar')[0] == 80, rect('#nav-bar')
    assert rect('#nav-bar .titlebar-buttonbox-container')[:2] == [0, -3]
    assert 'rail-narrow.svg' in v("return getComputedStyle(document.body).getPropertyValue('--rail-art')")
    slim = screenshot('vertical-slim-glass.png')
    assert slim.getpixel((10, 200))[:3] == (28, 60, 85), 'slim HISTORY panel missing'
    assert slim.getpixel((10, 450))[:3] == (255, 151, 123), 'slim TABS panel missing'
    assert slim.getpixel((10, 650))[:3] == (82, 89, 110), 'slim SYNC panel missing'
    assert slim.getpixel((30, 200))[:3] != (28, 60, 85), 'full-width rail still painted'
    v("Services.prefs.setBoolPref('titan.slimRail', false)")
    wait.until(lambda w: rect('#browser')[0] == 96)
    settle_chrome()
    assert rect('#nav-bar')[0] == 96, rect('#nav-bar')

    # Tab-group label in the collapsed launcher: a single-emoji name must
    # centre in its bubble. Firefox's 8px label padding leaves an 8px
    # content box in the fixed 24px label, pushing the glyph right; the
    # frame drops that padding when collapsed (see userChrome.css).
    v("window.BrowserCommands.openTab(); window.BrowserCommands.openTab()")
    wait.until(lambda _: v("return [...gBrowser.tabs].filter(t=>!t.pinned).every(t=>t.hasAttribute('fadein'))"))
    v("gBrowser.addTabGroup([...gBrowser.tabs].filter(t=>!t.pinned).slice(-2), {label:'🚧', color:'blue'})")
    wait.until(lambda _: v("return document.querySelectorAll('tab-group').length") == 1)
    if expanded():
        assert toggle_launcher() is False
    offset = v("""const lab=document.querySelector('.tab-group-label');
                  const b=lab.getBoundingClientRect();
                  const rg=document.createRange(); rg.selectNodeContents(lab);
                  const t=rg.getBoundingClientRect();
                  return (t.x + t.width / 2) - (b.x + b.width / 2)""")
    assert abs(offset) <= 1, offset
    v("gBrowser.removeTabGroup(gBrowser.tabGroups[0])")
    wait.until(lambda _: v("return document.querySelectorAll('tab-group').length") == 0)
    assert toggle_launcher() is True

    # Right-hand sidebar: no frame at all.
    v("Services.prefs.setBoolPref('sidebar.position_start', false)")
    wait.until(lambda _: v("return document.getElementById('sidebar-container').hasAttribute('sidebar-positionend')"))
    settle_chrome()
    assert rect('#browser')[0] == 0 and rect('#nav-bar')[0] == 0
    assert v("return getComputedStyle(document.body,'::before').content") in ('none', '')
    v("Services.prefs.setBoolPref('sidebar.position_start', true)")
    wait.until(lambda _: not v("return document.getElementById('sidebar-container').hasAttribute('sidebar-positionend')"))
    settle_chrome()
    assert rect('#browser')[0] == 96

    # Fullscreen in vertical mode has no frame inset.
    d.fullscreen_window()
    wait.until(lambda _: v("return document.documentElement.hasAttribute('inFullscreen')"))
    assert rect('#browser')[0] == 0
    d.set_window_rect(x=0, y=0, width=1040, height=820)
    wait.until(lambda w: rect('#browser')[0] == 96)

    # Back to horizontal: the frame is exactly where it started.
    v("for (const t of [...gBrowser.tabs]) if (t.pinned) gBrowser.unpinTab(t)")
    wait.until(lambda _: v("return document.querySelectorAll('#pinned-tabs-container .tabbrowser-tab').length") == 0)
    set_vertical(False)
    wait.until(lambda w: geometry(w)['#browser'] == [96, 112, 920, 668])
    assert geometry(d)['#browser'] == [96, 112, 920, 668]
    assert geometry(d)['#tabs-newtab-button'][2:] == [36, 28]
    with d.context('chrome'):
        settle(d)
        restored = Image.open(io.BytesIO(d.get_screenshot_as_png())).convert('RGB')
    for y in (12, 807):
        assert restored.getpixel((8, y))[:3] == (82, 89, 110), f'horizontal elbow at {y}'
    assert restored.getpixel((30, 200))[:3] == (28, 60, 85), 'horizontal rail not painted'
    assert restored.getpixel((30, 450))[:3] == (255, 151, 123), 'horizontal tabs panel missing'

    # The same opt-in works in horizontal mode; the legacy pref remains a fallback.
    v("Services.prefs.setBoolPref('titan.slimRail', true)")
    wait.until(lambda w: rect('#browser')[0] == 32)
    settle_chrome()
    assert rect('#browser') == [32, 112, 984, 668], rect('#browser')
    assert rect('#nav-bar') == [32, 70, 1000, 32], rect('#nav-bar')
    assert rect('#sidebar-button')[0] == 32, rect('#sidebar-button')
    assert rect('#tabbrowser-arrowscrollbox .tabbrowser-tab')[0] == 32
    assert rect('#TabsToolbar .titlebar-buttonbox-container')[:2] == [0, -3]
    slim = screenshot('horizontal-slim-glass.png')
    assert slim.getpixel((10, 200))[:3] == (28, 60, 85), 'horizontal slim HISTORY panel missing'
    assert slim.getpixel((10, 450))[:3] == (255, 151, 123), 'horizontal slim TABS panel missing'
    v("Services.prefs.setBoolPref('titan.slimRail', false)")
    wait.until(lambda w: rect('#browser')[0] == 96)
    v("Services.prefs.setBoolPref('titan.verticalSlimRail', true)")
    wait.until(lambda w: rect('#browser')[0] == 32)
    v("Services.prefs.setBoolPref('titan.verticalSlimRail', false)")
    wait.until(lambda w: rect('#browser')[0] == 96)
    settle_chrome()
    print('vertical: no-restart switch, visibility modes, expand/collapse, pin, reorder, history, widths, narrow, slim-rail pref, emoji group label, right sidebar, fullscreen and restore passed')
    print('horizontal: slim-rail pref and legacy fallback passed')
    set_vertical(True)


def check_split_view(d, wait):
    """Split View tabs: multiselect, active/inactive pairs, both layouts."""
    def v(script, *args):
        return chrome(d, script, *args)

    def settle_chrome():
        with d.context('chrome'):
            settle(d)

    def rect(selector):
        return v("const e=document.querySelector(arguments[0]); if(!e) return null;"
                 "const r=e.getBoundingClientRect(); return [r.x,r.y,r.width,r.height].map(Math.round)", selector)

    def set_vertical(value):
        v("Services.prefs.setBoolPref('sidebar.verticalTabs', arguments[0])", value)
        want = 'vertical' if value else 'horizontal'
        wait.until(lambda _: v("return document.getElementById('tabbrowser-tabs')?.getAttribute('orient')") == want)
        settle_chrome()

    def expanded():
        return v("return document.getElementById('tabbrowser-tabs').hasAttribute('expanded')")

    def toggle_launcher():
        before = expanded()
        v("return window.SidebarController.handleToolbarButtonClick()")
        wait.until(lambda _: expanded() != before)
        settle_chrome()

    def screenshot(name):
        with d.context('chrome'):
            settle(d)
            d.get_screenshot_as_file(str(OUT / name))

    def ensure_tabs(count=4):
        chrome(d, "while (gBrowser.tabs.length < arguments[0]) window.BrowserCommands.openTab();"
                  "for (const t of [...gBrowser.tabs].slice(0, Math.max(0, gBrowser.tabs.length - arguments[0])))"
                  "  gBrowser.removeTab(t, { animate: false });", count)
        wait.until(lambda _: v("return gBrowser.tabs.length") == count)
        wait.until(lambda _: v("return [...gBrowser.tabs].every(t=>t.hasAttribute('fadein'))"))

    def pair_colors():
        return v("return [...document.querySelectorAll('tab-split-view-wrapper .tab-background')]"
                 ".map(b=>getComputedStyle(b).backgroundColor)")

    def pair_boxes():
        return v("return [...document.querySelectorAll('tab-split-view-wrapper .tab-background')].map(b=>{"
                 "const r=b.getBoundingClientRect(); return [r.x,r.y,r.width,r.height].map(Math.round)})")

    def open_pair(first_index, second_index):
        v("""const ts=[...document.querySelectorAll('#tabbrowser-arrowscrollbox > .tabbrowser-tab')];
          const a=ts[arguments[0]], b=ts[arguments[1]];
          gBrowser.selectedTab=a; gBrowser.addToMultiSelectedTabs(b);
          gBrowser.addTabSplitView([a, b], { insertBefore: a }); return [a===b];""",
          first_index, second_index)
        wait.until(lambda _: v("return document.querySelectorAll('tab-split-view-wrapper').length") == 1)
        wait.until(lambda _: v("return document.querySelector('tab-split-view-wrapper')?.hasAttribute('hasactivetab')"))
        settle_chrome()

    def unsplit():
        v("const w=document.querySelector('tab-split-view-wrapper');"
          "if (w) w.tabs[0].splitview.unsplitTabs('menu_separate');")
        wait.until(lambda _: v("return document.querySelectorAll('tab-split-view-wrapper').length") == 0)
        settle_chrome()

    def select_outside_pair():
        v("const t=[...gBrowser.tabs].find(t=>!t.splitview); gBrowser.selectedTab=t;")
        wait.until(lambda _: v("return !document.querySelector('tab-split-view-wrapper').hasAttribute('hasactivetab')"))
        settle_chrome()

    def select_pair_tab():
        v("gBrowser.selectedTab=document.querySelector('tab-split-view-wrapper').tabs[0]")
        wait.until(lambda _: v("return document.querySelector('tab-split-view-wrapper').hasAttribute('hasactivetab')"))
        settle_chrome()

    PEACH = 'rgb(255, 151, 123)'
    STEEL = 'rgb(82, 89, 110)'
    d.set_window_size(1040, 820)
    v("Services.prefs.setStringPref('sidebar.visibility', 'always-show')")
    set_vertical(True)
    if not expanded():
        toggle_launcher()
    ensure_tabs()

    # Vertical expanded: side-by-side panes in one regular pill row.
    open_pair(0, 1)
    assert pair_colors() == [PEACH, PEACH], pair_colors()
    wrapper = rect('tab-split-view-wrapper')
    boxes = pair_boxes()
    assert wrapper[2:] == [231, 28], wrapper
    assert all(box[3] == 28 for box in boxes), boxes
    assert boxes[1][0] == boxes[0][0] + boxes[0][2] + 2, boxes
    assert v("return getComputedStyle(document.querySelector('tab-split-view-wrapper')).outlineStyle") == 'none'
    assert v("return getComputedStyle(document.querySelector('tab-split-view-wrapper .tab-background')).borderRadius") == '14px 0px 0px 14px'
    screenshot('split-view-vertical-glass.png')

    # Inactive pair: steel pills joined by the core divider, not mistaken for active.
    select_outside_pair()
    assert pair_colors() == [STEEL, STEEL], pair_colors()
    assert v("const c=getComputedStyle(document.querySelector('tab-split-view-wrapper'));"
             "return c.backgroundImage.startsWith('linear-gradient')") is True
    select_pair_tab()

    # Collapsed: two 28px chips stacked in the same column as a regular tab.
    toggle_launcher()
    assert expanded() is False
    normal = v("const b=document.querySelector('#tabbrowser-arrowscrollbox > .tabbrowser-tab .tab-background').getBoundingClientRect();"
               "return [b.x,b.y,b.width,b.height].map(Math.round)")
    wrapper = rect('tab-split-view-wrapper')
    boxes = pair_boxes()
    assert wrapper[0] == normal[0] and wrapper[2:] == [28, 58], (wrapper, normal)
    assert all(box[2:] == [28, 28] for box in boxes), boxes
    assert boxes[1][1] == boxes[0][1] + 28 + 2, boxes
    assert pair_colors() == [PEACH, PEACH], pair_colors()
    screenshot('split-view-collapsed-glass.png')
    toggle_launcher()
    unsplit()

    # Horizontal: the second tab shows as selected as soon as it is multiselected.
    set_vertical(False)
    ensure_tabs()
    v("const ts=[...document.querySelectorAll('#tabbrowser-arrowscrollbox > .tabbrowser-tab')];"
      "const a=ts[1], b=ts[2]; gBrowser.selectedTab=a; gBrowser.addToMultiSelectedTabs(b);")
    wait.until(lambda _: v("return document.querySelectorAll('#tabbrowser-arrowscrollbox > .tabbrowser-tab')[2].hasAttribute('multiselected')"))
    settle_chrome()
    selected_colors = v("const ts=[...document.querySelectorAll('#tabbrowser-arrowscrollbox > .tabbrowser-tab')];"
                        "return [ts[1],ts[2]].map(t=>getComputedStyle(t.querySelector('.tab-background')).backgroundColor)")
    assert selected_colors == [PEACH, PEACH], selected_colors
    screenshot('split-view-multiselect-glass.png')

    # Opening Split View keeps both 28px pills on the tab row, separated by 4px.
    v("const ts=[...document.querySelectorAll('#tabbrowser-arrowscrollbox > .tabbrowser-tab')];"
      "const a=ts[1], b=ts[2]; gBrowser.addTabSplitView([a, b], { insertBefore: a });")
    wait.until(lambda _: v("return document.querySelectorAll('tab-split-view-wrapper').length") == 1)
    wait.until(lambda _: v("return document.querySelector('tab-split-view-wrapper').hasAttribute('hasactivetab')"))
    settle_chrome()
    assert geometry(d)['#browser'] == [96, 112, 920, 668], geometry(d)['#browser']
    wrapper = rect('tab-split-view-wrapper')
    boxes = pair_boxes()
    normal = v("const b=document.querySelector('#tabbrowser-arrowscrollbox > .tabbrowser-tab .tab-background').getBoundingClientRect();"
               "return [b.x,b.y,b.width,b.height].map(Math.round)")
    assert wrapper[2:] == [308, 28] and wrapper[1] == normal[1], (wrapper, normal)
    assert all(box[3] == 28 and box[1] == normal[1] for box in boxes), boxes
    assert boxes[1][0] == boxes[0][0] + boxes[0][2] + 4, boxes
    assert pair_colors() == [PEACH, PEACH], pair_colors()
    assert v("return [...document.querySelectorAll('tab-split-view-wrapper .tab-background')]"
             ".map(b=>getComputedStyle(b).borderRadius)") == ['0px', '0px']
    assert v("return getComputedStyle(document.querySelector('tab-split-view-wrapper')).outlineStyle") == 'none'
    screenshot('split-view-horizontal-glass.png')

    select_outside_pair()
    assert pair_colors() == [STEEL, STEEL], pair_colors()
    assert v("const c=getComputedStyle(document.querySelector('tab-split-view-wrapper'));"
             "return c.backgroundImage.startsWith('linear-gradient')") is True
    select_pair_tab()
    unsplit()

    # First-position pair rounds only its leading pane.
    open_pair(0, 1)
    assert v("return [...document.querySelectorAll('tab-split-view-wrapper .tab-background')]"
             ".map(b=>getComputedStyle(b).borderRadius)") == ['14px 0px 0px 14px', '0px']
    unsplit()

    # A pair inside a tab group keeps the same 28px pills.
    ensure_tabs()
    v("gBrowser.addTabGroup([...document.querySelectorAll('#tabbrowser-arrowscrollbox > .tabbrowser-tab')].slice(-2),"
      "{ label: 'Split', color: 'blue' })")
    wait.until(lambda _: v("return document.querySelectorAll('tab-group').length") == 1)
    v("const tg=document.querySelector('tab-group'); const ts=[...tg.querySelectorAll('.tabbrowser-tab')];"
      "gBrowser.selectedTab=ts[0]; gBrowser.addToMultiSelectedTabs(ts[1]);"
      "gBrowser.addTabSplitView(ts, { insertBefore: ts[0] });")
    wait.until(lambda _: v("return document.querySelector('tab-split-view-wrapper')?.parentElement === document.querySelector('tab-group')"))
    wait.until(lambda _: v("return document.querySelector('tab-split-view-wrapper')?.hasAttribute('hasactivetab')"))
    settle_chrome()
    assert pair_colors() == [PEACH, PEACH], pair_colors()
    assert rect('tab-split-view-wrapper')[2:] == [308, 28], rect('tab-split-view-wrapper')
    assert all(box[3] == 28 for box in pair_boxes()), pair_boxes()
    unsplit()
    v("gBrowser.removeTabGroup(gBrowser.tabGroups[0])")
    wait.until(lambda _: v("return document.querySelectorAll('tab-group').length") == 0)
    print('split view: multiselect highlight, active/inactive pair, vertical expanded/collapsed, horizontal and grouped pair passed')


def check_light_theme_contrast(d, wait):
    v = lambda script, *args: chrome(d, script, *args)

    def settle_chrome():
        with d.context('chrome'):
            settle(d)

    v("Services.prefs.setBoolPref('sidebar.verticalTabs', false)")
    wait.until(lambda _: v("return document.getElementById('tabbrowser-tabs')?.getAttribute('orient')") == 'horizontal')
    v("window.setToolbarVisibility(document.getElementById('PersonalToolbar'), 'always', true, false)")
    wait.until(lambda _: geometry(d)['#PersonalToolbar'][3] > 0)
    v("Services.prefs.setBoolPref('sidebar.revamp', true);"
      "Services.prefs.setBoolPref('sidebar.position_start', false);"
      "Services.prefs.setStringPref('sidebar.visibility', 'always-show');"
      "window.SidebarController.updateUIState({launcherVisible: true});")

    light_manifest = {
        'manifest_version': 2,
        'name': 'Titan Test Light Theme',
        'version': '1.0',
        'browser_specific_settings': {
            'gecko': {'id': 'titan-test-light@roskos.me'}
        },
        'theme': {
            'colors': {
                'frame': '#ffffff',
                'tab_background_text': '#15141a',
                'toolbar': '#ffffff',
                'toolbar_text': '#15141a',
                'bookmark_text': '#15141a',
                'icons': '#15141a',
                'toolbar_field': '#f0f0f4',
                'toolbar_field_text': '#15141a',
                'toolbar_field_focus': '#ffffff',
                'toolbar_field_text_focus': '#15141a',
                'sidebar': '#ffffff',
                'sidebar_text': '#15141a',
            },
            'properties': {'color_scheme': 'light'},
        },
    }
    try:
        with TemporaryDirectory(prefix='titan-light-') as folder:
            xpi = Path(folder) / 'light-theme.xpi'
            with ZipFile(xpi, 'w') as zf:
                zf.writestr('manifest.json', json.dumps(light_manifest))
            d.install_web_extension(str(xpi), permanent=False)
            wait.until(lambda _: v("return Services.prefs.getStringPref('extensions.activeThemeID','')") == 'titan-test-light@roskos.me')
            wait.until(lambda _: v(
                "const sm=document.querySelector('sidebar-main');"
                "return !!sm?.shadowRoot?.querySelector('moz-button')?.shadowRoot?.querySelector('img');"
            ))
            settle_chrome()
            colors = v("""
                const cs = el => el ? getComputedStyle(el) : null;
                const sm = document.querySelector('sidebar-main');
                const smImg = sm?.shadowRoot?.querySelector('moz-button')?.shadowRoot?.querySelector('img');
                const ub = document.querySelector('#urlbar');
                const wasOpen = ub.hasAttribute('open');
                let ubOpenBg = null, ubOpenColor = null;
                try {
                  ub.setAttribute('open', 'true');
                  ubOpenBg = cs(ub.querySelector('.urlbar-background'))?.backgroundColor;
                  ubOpenColor = cs(ub)?.color;
                } finally {
                  if (!wasOpen) ub.removeAttribute('open');
                }
                return {
                  alltabs: cs(document.querySelector('#alltabs-button .toolbarbutton-icon'))?.fill,
                  sidebarBtn: cs(document.querySelector('#sidebar-button .toolbarbutton-icon'))?.fill,
                  bookmark: cs(document.querySelector('#PersonalToolbar toolbarbutton .toolbarbutton-icon'))?.fill,
                  trust: cs(document.querySelector('#trust-icon'))?.fill,
                  star: cs(document.querySelector('#star-button'))?.fill,
                  ubOpenBg,
                  ubOpenColor,
                  back: cs(document.querySelector('#back-button .toolbarbutton-icon'))?.fill,
                  menu: cs(document.querySelector('#PanelUI-menu-button .toolbarbutton-icon'))?.fill,
                  newtab: cs(document.querySelector('#tabs-newtab-button .toolbarbutton-icon'))?.fill,
                  sidebarMainImg: smImg ? cs(smImg).fill : null,
                };
            """)
        star = 'rgb(243, 244, 247)'
        silver = 'rgb(210, 213, 223)'
        ink = 'rgb(23, 27, 36)'
        black = 'rgb(0, 0, 0)'
        expected = {
            'alltabs': star,
            'sidebarBtn': star,
            'bookmark': star,
            'trust': silver,
            'star': silver,
            'ubOpenBg': ink,
            'ubOpenColor': star,
            'back': black,
            'menu': black,
            'newtab': black,
            'sidebarMainImg': star,
        }
        assert colors == expected, f'light theme contrast mismatch: {colors!r} != {expected!r}'
    finally:
        v("window.setToolbarVisibility(document.getElementById('PersonalToolbar'), 'never', true, false);"
          "Services.prefs.setBoolPref('sidebar.position_start', true);")
        d.install_web_extension(str(ROOT / 'dist/titan-lcars-theme.xpi'), permanent=False)
        wait.until(lambda _: v("return Services.prefs.getStringPref('extensions.activeThemeID','')") == 'titan-lcars-theme@roskos.me')
        settle_chrome()
    print('light theme contrast: toolbar, urlbar, bookmarks and sidebar-main passed')


def check_menu_badges(d, wait):
    """Doorhanger-only menu badges stay hidden; actionable badges and banners render."""
    v = lambda script, *args: chrome(d, script, *args)

    def settle_chrome():
        with d.context('chrome'):
            settle(d)

    def notifications(script, *args):
        return v("const { AppMenuNotifications } = "
                 "ChromeUtils.importESModule('resource://gre/modules/AppMenuNotifications.sys.mjs');"
                 + script, *args)

    def badge():
        return v("""const btn=document.getElementById('PanelUI-menu-button');
            const b=btn.querySelector('.toolbarbutton-badge');
            const c=getComputedStyle(b), r=b.getBoundingClientRect();
            return {status:btn.getAttribute('badge-status'), display:c.display,
                    width:Math.round(r.width), height:Math.round(r.height),
                    bgImg:c.backgroundImage};""")

    def open_menu():
        v("document.getElementById('PanelUI-menu-button').click()")
        wait.until(lambda _: v("return document.getElementById('appMenu-popup').state === 'open'"))
        settle_chrome()

    def close_menu():
        v("const p=document.getElementById('appMenu-popup'); if (p.state !== 'closed') p.hidePopup();"
          "if (PanelUI.isNotificationPanelOpen) PanelUI.notificationPanel.hidePopup();")
        wait.until(lambda _: v("return document.getElementById('appMenu-popup').state === 'closed'"))

    def assert_hidden(label):
        state = badge()
        assert state['display'] == 'none' and state['width'] == 0 and state['height'] == 0, (label, state)

    try:
        # Installing the theme and the New Tab add-on back-to-back strands the
        # older theme-installed entry (dismissed without calling onDismissed).
        notifications("AppMenuNotifications.showNotification('theme-installed', {callback:()=>{}}, null, "
                      "{onDismissed:()=>AppMenuNotifications.removeNotification('theme-installed')})")
        wait.until(lambda _: notifications("return AppMenuNotifications.notifications.some("
                                           "n=>n.id==='theme-installed' && !n.dismissed)"))
        notifications("AppMenuNotifications.showNotification('addon-installed', {callback:()=>{}}, null, "
                      "{onDismissed:()=>AppMenuNotifications.removeNotification('addon-installed')})")
        wait.until(lambda _: notifications("return AppMenuNotifications.notifications.some("
                                           "n=>n.id==='addon-installed' && !n.dismissed)"))
        notifications("AppMenuNotifications.removeNotification('addon-installed')")
        wait.until(lambda _: badge()['status'] == 'theme-installed')
        assert_hidden('orphaned theme-installed')
        open_menu()
        assert_hidden('orphaned theme-installed with menu open')
        assert v("""const banner=PanelUI.mainView.querySelector('#appMenu-update-banner');
            return banner.hidden && PanelUI.addonNotificationContainer.children.length === 0;""")
        close_menu()
        notifications("AppMenuNotifications.removeNotification('theme-installed')")
        wait.until(lambda _: badge()['status'] is None)

        # Direct addon-installed state, both outside and inside an open menu.
        notifications("AppMenuNotifications.showNotification('addon-installed', {callback:()=>{}}, null, "
                      "{dismissed:true})")
        wait.until(lambda _: badge()['status'] == 'addon-installed')
        assert_hidden('addon-installed dismissed')
        open_menu()
        assert_hidden('addon-installed with menu open')
        close_menu()
        notifications("AppMenuNotifications.removeNotification('addon-installed')")
        wait.until(lambda _: badge()['status'] is None)

        # Actionable update notification keeps its mint SVG badge and banner.
        notifications("AppMenuNotifications.showNotification('update-restart', {callback:()=>{}}, null, "
                      "{dismissed:true})")
        wait.until(lambda _: badge()['status'] == 'update-restart')
        state = badge()
        assert state['display'] == 'flex' and state['width'] > 0 and state['height'] > 0, state
        assert 'notification-fill-12.svg' in state['bgImg'], state
        open_menu()
        banner = v("""const b=PanelUI.mainView.querySelector('#appMenu-update-banner');
            const c=getComputedStyle(b), r=b.getBoundingClientRect();
            return {hidden:b.hidden, display:c.display, width:Math.round(r.width),
                    height:Math.round(r.height), title:b.querySelector('#appMenu-update-banner-title')?.textContent};""")
        assert not banner['hidden'] and banner['display'] == 'flex' and banner['width'] > 0 and banner['height'] > 0, banner
        assert banner['title'], banner
        close_menu()
        notifications("AppMenuNotifications.removeNotification('update-restart')")
        wait.until(lambda _: badge()['status'] is None)

        # Other actionable badges keep their warning triangle.
        for status in ('addon-alert', 'fxa-needs-authentication'):
            notifications("AppMenuNotifications.showBadgeOnlyNotification(arguments[0])", status)
            wait.until(lambda _: badge()['status'] == status)
            state = badge()
            assert state['display'] == 'flex' and state['width'] > 0 and state['height'] > 0, (status, state)
            assert 'warning-fill-12.svg' in state['bgImg'], (status, state)
            notifications("AppMenuNotifications.removeNotification(arguments[0])", status)
            wait.until(lambda _: badge()['status'] is None)
    finally:
        close_menu()
        notifications("AppMenuNotifications.removeNotification("
                      "/^(?:theme-installed|addon-installed|update-restart|addon-alert|fxa-needs-authentication)$/)")
    assert notifications("return AppMenuNotifications.notifications.length") == 0
    print('menu badges: doorhanger-only badges hidden; action badges and update banner passed')


def run(d, frame):
    d.set_window_size(1040, 820)
    for part in ('theme', 'newtab'):
        d.install_web_extension(str(ROOT / f'dist/titan-lcars-{part}.xpi'), permanent=False)
    wait = WebDriverWait(d, 10)
    wait.until(lambda w: chrome(w, "return Services.prefs.getStringPref('extensions.activeThemeID','')") == 'titan-lcars-theme@roskos.me')
    wait.until(lambda w: chrome(w, "return window.BROWSER_NEW_TAB_URL.startsWith('moz-extension:')"))
    chrome(d, 'window.BrowserCommands.openTab()')
    d.switch_to.window(d.window_handles[-1])
    wait.until(lambda w: w.execute_script("return document.querySelectorAll('#shortcuts-grid a').length===6 && /^[0-9]+$/.test(document.querySelector('#readout-addons').textContent)"))
    wait.until(lambda w: w.execute_script("return document.getElementById('wallpaper')?.naturalWidth > 0 && !document.getElementById('choose').disabled"))
    settle(d)
    print('Firefox',d.capabilities['browserVersion'],'frame',frame,'focus after WebDriver switch',chrome(d,"return document.activeElement.id"))
    print(geometry(d))
    with d.context('chrome'):
        settle(d)
        window = Image.open(io.BytesIO(d.get_screenshot_as_png()))
    assert window.size == (1040,820), window.size
    pair('main' if frame else 'theme-only',window)
    if not frame:
        return
    assert geometry(d)['#browser']==[96,112,920,668]
    for y in (12, 807):
        assert window.getpixel((8, y))[:3] == (82,89,110), 'gap under outer elbow'
    assert window.getpixel((30,200))[:3] == (28,60,85), 'rail not painted'
    assert window.getpixel((30,450))[:3] == (255,151,123), 'tabs panel missing'
    assert chrome(d, '''const bar=document.querySelector('.urlbar-input-container'), input=document.querySelector('#urlbar-input');
        return input.getBoundingClientRect().left >= bar.getBoundingClientRect().left + 64 &&
          [...bar.querySelectorAll('#trust-icon-container, #identity-box, #remote-control-box, #page-action-buttons')]
          .filter(e=>e.clientWidth).every(e=>e.getBoundingClientRect().left>=bar.getBoundingClientRect().left+64) &&
          document.elementFromPoint(bar.getBoundingClientRect().left+32,bar.getBoundingClientRect().top+16)===bar''')
    # End cap: a narrow blue half-pill after the page actions, flush with the
    # field's right edge, with the background rounded to meet it.
    assert chrome(d, '''const bar=document.querySelector('.urlbar-input-container');
        const cap=getComputedStyle(bar,'::after'), bg=document.querySelector('.urlbar-background');
        const b=bar.getBoundingClientRect();
        return cap.content === '"" / ""' && cap.backgroundColor === 'rgb(42, 113, 147)' &&
          cap.borderRadius === '0px 16px 16px 0px' && getComputedStyle(bg).borderRadius === '16px' &&
          document.elementFromPoint(b.right-8,b.top+16)===bar'''), 'urlbar end cap missing'
    urlbar = geometry(d)['#urlbar']
    assert window.getpixel((urlbar[0]+urlbar[2]-8, urlbar[1]+16))[:3] == (42,113,147), 'urlbar end cap not painted'
    assert geometry(d)['#tabs-newtab-button'][2:]==[36,28]
    for width in (920,560,859,860,1280,2560):
        height = 720 if width == 560 else 668
        d.set_window_size(width+120,height+152)
        settle(d)
        metrics = d.execute_script('''const $=s=>document.querySelector(s),box=s=>$(s).getBoundingClientRect();
          return [innerWidth,innerHeight,document.documentElement.scrollWidth,
          box('.clock-time').height,box('.search-row').y,box('.search-row').width,
          box('.shortcuts .rule').top-box('#shortcuts-label').bottom,
          getComputedStyle($('.shortcuts-grid')).gridTemplateColumns.split(' ').length,
          box('.readout-num').height,...Array.from(document.querySelectorAll('.readout-num'),e=>e.textContent)]''')
        print(width,metrics)
        if width in (920,560):
            pair('newtab-wide' if width==920 else 'newtab-narrow', Image.open(io.BytesIO(d.get_screenshot_as_png())))
        assert metrics[0:3]==[width,height,width] and metrics[6]==6 and metrics[7]==(3 if width>=860 else 2), metrics
        if width==920: assert metrics[3:6]==[150,214,500] and metrics[8]==64
        if width==560:
            assert metrics[3:6]==[96,148,512] and metrics[8]==44
            # Narrow: the decorative URL segment and end cap give their width back.
            assert chrome(d, """const bar=document.querySelector('.urlbar-input-container');
              return getComputedStyle(bar,'::before').content==='none' &&
                getComputedStyle(bar,'::after').content==='none' &&
                getComputedStyle(document.querySelector('.urlbar-background')).borderRadius==='16px'""")
            print('narrow URL input', geometry(d)['#urlbar-input'])
            with d.context('chrome'):
                d.get_screenshot_as_file(str(OUT / 'frame-narrow-glass.png'))
    d.set_window_size(1040,820)
    check_wallpaper(d, wait)
    check_calendar(d, wait)
    for mode in ('always','never'):
        chrome(d, "window.setToolbarVisibility(document.getElementById('PersonalToolbar'),arguments[0],true,false)", mode)
        wait.until(lambda w: (geometry(w)['#PersonalToolbar'][3] > 0) == (mode=='always'))
        g=geometry(d)
        print('bookmarks',mode,g['#PersonalToolbar'],g['#browser'])
        assert g['#browser'][1] == g['#navigator-toolbox'][3]
    chrome(d, "document.getElementById('PanelUI-menu-button').click()")
    wait.until(lambda w: chrome(w, "return document.getElementById('appMenu-popup').state === 'open'"))
    print('menu open', chrome(d,'''let e=document.querySelector('#appMenu-popup .subviewbutton');return [e?.id, e && getComputedStyle(e).fontFamily,document.querySelector('#appMenu-popup').getBoundingClientRect().width]'''))
    with d.context('chrome'):
        settle(d)
        d.get_screenshot_as_file(str(OUT / 'menu-glass.png'))
    chrome(d, "document.getElementById('appMenu-popup').hidePopup()")
    for state in (True,False):
        chrome(d, "if (arguments[0]) window.SidebarController.show('viewHistorySidebar'); else window.SidebarController.hide()",state)
        wait.until(lambda w: chrome(w, 'return window.SidebarController.isOpen')==state)
        print('sidebar',state,geometry(d)['#tabbrowser-tabbox'])
    d.fullscreen_window()
    wait.until(lambda w: chrome(w,"return document.documentElement.hasAttribute('inFullscreen')"))
    assert geometry(d)['#browser'][0] == 0
    print('fullscreen: no frame inset')
    d.set_window_rect(x=0,y=0,width=1040,height=820)
    wait.until(lambda w: geometry(w)['#browser'][0] == 96)
    for private in (False, True):
        original = d.current_window_handle
        handles = set(d.window_handles)
        chrome(d, 'window.OpenBrowserWindow({private:arguments[0]})',private)
        wait.until(lambda w: set(w.window_handles)-handles)
        d.switch_to.window(next(iter(set(d.window_handles)-handles)))
        wait.until(lambda w: chrome(w, 'return !!window.gBrowserInit?.delayedStartupFinished && !!window.gBrowser?.selectedBrowser'))
        chrome(d, 'window.BrowserCommands.openTab()')
        wait.until(lambda w: len(set(w.window_handles)-handles)>=2)
        wait.until(lambda w: chrome(w, "return window.gBrowser.currentURI.spec !== 'about:blank'"))
        info=chrome(d,"return [window.gBrowser.currentURI.scheme, window.gBrowser.currentURI.filePath, document.activeElement.id]")
        print('private' if private else 'normal', info)
        assert info[0:2] == (['about','privatebrowsing'] if private else ['moz-extension','/newtab.html'])
        d.switch_to.window(original)
    if frame:
        check_menu_badges(d, wait)
        check_vertical(d, wait)
        check_split_view(d, wait)
        check_light_theme_contrast(d, wait)


if __name__ == '__main__':
    os.environ['MOZ_HEADLESS']='1'
    for frame in (False, True):
        with TemporaryDirectory(prefix='titan-only-') as folder, start(frame,folder) as driver:
            run(driver,frame)
