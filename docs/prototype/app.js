'use strict'
const one = s => document.querySelector(s)
const screen = one('#screen')
const role = one('#role')
const scenario = one('#scenario')
const demo = one('#demo')
const point = 'Как устроена PR-кампания'
const credited = 'Начислено'
const waiting = 'На проверке'
const participant = 'Участник'
const volunteer = 'Волонтёр'
const escape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]))
const button = (action, label, primary = false) =>
  `<button data-action="${action}" class="${primary ? 'primary' : ''}">${label}</button>`
const row = (label, value) => `<div class="row"><span>${label}</span><strong>${value}</strong></div>`
const title = text => `<h1>${text}</h1>`
const balance = () => entries.filter(e => e.status === credited).reduce((sum,e) => sum + e.amount, 0)
let profile, entries, opened, page, message, pendingTimer
function reset() {
  profile = 'Анна Миронова'
  entries = []
  opened = true
  role.value = participant
  scenario.selectedIndex = 0
  go('wallet')
}
function go(next, note = '') {
  clearTimeout(pendingTimer)
  demo.open = false
  page = next
  message = note
  render()
  screen.focus({preventScroll:true})
  window.scrollTo(0,0)
}
function history() {
  return entries.length ? entries.slice().reverse().map(e =>
    `<article><strong>${escape(e.label)} · ${e.amount}</strong><small>${e.time} МСК · ${e.status}</small>${e.reason ? escape(e.reason) : ''}</article>`).join('') : '<p>История пока пуста.</p>'
}
function add(label, amount, kind, status, url = '') {
  const time = new Intl.DateTimeFormat('ru-RU', {dateStyle:'short',timeStyle:'short',timeZone:'Europe/Moscow'}).format(Date.now())
  entries.push({label, amount, kind, status, time, url})
}
const schedule = () => title('Программа') + '<article><small>10:00–10:45 МСК · Зал А</small><h2>'+point+'</h2><p>Мария Белова разберёт запуск кампании на примере студенческого форума.</p>'+row('Посещение','10 коинов')+row('Вопрос спикеру','5 коинов')+'</article><article><small>10:45–11:00 МСК · Фойе</small><h2>Перерыв</h2></article>'
function ranking(full) {
  const sample = [30,30,24,20,18,15,12,10,8,6,3].map((v,i)=>({name:'Участник '+(i+1),v}))
  if (profile) sample.push({name:full ? profile : 'Вы',v:balance()})
  sample.sort((a,b)=>b.v-a.v)
  let rank = 0
  return title(full ? 'Полный рейтинг' : 'Топ-10') + sample.slice(0,full ? sample.length : 10).map((p,i)=>{
    if (!i || p.v !== sample[i-1].v) rank=i+1
    return row(rank+'. '+escape(p.name), p.v)
  }).join('')
}
function moderation() {
  const queue = entries.map((entry,id)=>({entry,id})).filter(x=>x.entry.status===waiting)
  return title('Проверка публикаций') + (queue.length ? queue.map(({entry:e,id})=>
    `<article><strong>${escape(e.label)} · ${e.amount}</strong><p>${escape(profile)} · @demo_user</p><small>${e.time} МСК · ${waiting}</small><p><a href="${escape(e.url)}" target="_blank" rel="noopener noreferrer">Открыть публикацию</a></p><form data-form="decision" data-id="${id}"><label>Причина отказа<input name="reason"></label><button value="approve" class="primary">Одобрить</button><button value="reject">Отклонить</button></form></article>`).join('') : '<p>Заявок на проверку пока нет.</p>')
}
function render() {
  const isUser = role.value === participant
  const isVolunteer = role.value === volunteer
  const nav = isUser ? [['wallet','Баллы'],['program','Программа'],['top','Топ-10'],['help','Помощь']] :
    isVolunteer ? [['points','Пункты']] : [['staff','Обзор'],['points','Пункты'],['queue','Заявки'],['ranking','Рейтинг']]
  const section = ({post:'wallet',scan:'wallet',claim:'wallet',loading:'wallet',code:'points',manual:'staff',operations:'staff'})[page] || page
  one('nav').innerHTML = ['bot','register'].includes(page) ? '' : nav.map(([id,text])=>
    `<button data-action="${id}" ${id===section ? 'aria-current="page"' : ''}>${text}</button>`).join('')
  let body
  switch(page) {
    case 'bot': body=title('Первый вход по QR')+'<p>Для получения баллов зарегистрируйтесь, затем повторно отсканируйте QR-код.</p>'+button('register','Открыть Mini App',true); break
    case 'register': body=title('Регистрация')+'<form data-form="register"><label>ФИО<input name="name" autocomplete="name" required maxlength="120"></label><small>Тестовый Telegram ID · 10001</small><button class="primary">Завершить регистрацию</button></form>'; break
    case 'wallet': body=title('Баллы')+`<section class="hero">Ваш баланс<strong>${balance()}</strong>коинов</section>`+button('scan','Сканировать QR',true)+button('post','Получить баллы за публикацию')+'<h2>История</h2>'+history(); break
    case 'program': body=schedule(); break
    case 'top': case 'ranking': body=ranking(page==='ranking'); break
    case 'help': body=title('Правила и помощь')+'<p>Покажите волонтёру, как вы сканируете QR на месте. Проверьте название пункта и подтвердите получение баллов.</p><p>Ссылка на клип или сторис отправляется из раздела «Баллы». Решение проверяющего появится в истории.</p><p>Если не получается открыть код, обратитесь к волонтёру пункта.</p>'; break
    case 'scan': body=title('Сканирование QR')+'<p>Для проверки макета откройте пример кода с пункта выдачи.</p>'+button('read','Считать тестовый QR',true); break
    case 'loading': body=title('Проверяем QR…'); break
    case 'claim': body=title(point)+row('За посещение','10 коинов')+button('receive','Получить баллы',true); break
    case 'post': body=title('Баллы за публикацию')+'<form data-form="post"><label>Публикация<select name="type"><option>ВК Клип</option><option>Сторис ВКонтакте</option></select></label><label>Ссылка<input name="url" required type="url" placeholder="https://vk.com/…"></label><p>Клип — 5 коинов, сторис — 1. Начисление после проверки.</p><button class="primary">Отправить на проверку</button></form>'; break
    case 'staff': body=title(role.value)+row(escape(profile || 'Регистрация ожидается'),balance()+' коинов')+button('manual','Ручное начисление',true)+(role.value==='Админ' ? button('operations','Общий список операций') : ''); break
    case 'operations': body=title('Операции')+history(); break
    case 'manual': body=title('Ручное начисление')+`<form data-form="manual"><p>Получатель · ${escape(profile || 'Регистрация ожидается')}</p><label>Сумма<input name="amount" type="number" min="1" step="1" required></label><label>Причина<input name="reason" required></label><button class="primary">Начислить</button></form>`; break
    case 'queue': body=moderation(); break
    case 'points': body=title('Пункты выдачи')+'<article><small>Зал А · Посещение</small><h2>'+point+'</h2>'+row('Окно выдачи',opened?'Открыто':'Закрыто')+button('code','Показать QR',true)+(isVolunteer?'':button('toggle',opened?'Остановить выдачу':'Открыть выдачу'))+'</article>'; break
    case 'code': body=title('QR для показа')+'<article><strong>'+point+'</strong><img src="qr.svg" alt="Демонстрационный QR пункта посещения"><small>Тестовый код · 10 коинов · '+(opened?'Окно открыто':'Окно закрыто')+'</small></article>'+button('points','К пунктам'); break
  }
  screen.innerHTML=(message ? `<p class="notice" role="status">${escape(message)}</p>`:'')+body
}
role.onchange=()=>go(role.value===participant ? (profile?'wallet':'register') : role.value===volunteer?'points':'staff')
document.addEventListener('click',event=>{
  const action=event.target.closest('[data-action]')?.dataset.action
  if (!action) return
  switch(action) {
    case 'reset': reset(); break
    case 'first': reset(); profile=''; go('bot'); break
    case 'toggle': opened=!opened; go('points'); break
    case 'read':
      go('loading')
      pendingTimer=setTimeout(()=>{
        if (scenario.value==='Нет связи') go('scan','Нет связи. Выберите обычный сценарий и повторите сканирование.')
        else if (scenario.value==='Неизвестный код') go('scan','Этот код не относится к пункту выдачи.')
        else go('claim')
      },500)
      break
    case 'receive':
      if (entries.some(e=>e.kind==='qr')) go('wallet','Баллы уже начислены · 10 коинов.')
      else if (!opened || scenario.value==='Закрытый QR') go('scan','Окно выдачи закрыто.')
      else if (scenario.value==='Минутная пауза') go('scan','До следующей выдачи осталось 35 секунд.')
      else { add(point,10,'qr',credited); go('wallet','Начислено 10 коинов.') }
      break
    default: go(action)
  }
})
document.addEventListener('submit',event=>{
  event.preventDefault()
  const form=event.target, data=new FormData(form)
  const value=name=>String(data.get(name)??'').trim()
  switch(form.dataset.form) {
    case 'register':
      if (!value('name')) return
      profile=value('name'); go('wallet','Регистрация завершена. Повторно отсканируйте QR-код.'); break
    case 'post': {
      const url=new URL(value('url'))
      if (url.protocol!=='https:') { form.elements.url.setCustomValidity('Введите ссылку HTTPS'); form.reportValidity(); return }
      const label=value('type')
      add(label,label==='ВК Клип'?5:1,'post',waiting,url.href); go('wallet','Заявка отправлена.'); break
    }
    case 'decision': {
      const entry=entries[Number(form.dataset.id)]
      if (entry.status!==waiting) return
      const approved=event.submitter?.value==='approve'
      if (!approved && !value('reason')) {form.elements.reason.setCustomValidity('Укажите причину отказа'); form.reportValidity(); return}
      entry.status=approved?credited:'Отклонено'
      entry.reason=approved?'':value('reason')
      go('queue','Решение сохранено.'); break
    }
    case 'manual':
      if (!profile) {go('staff','Получатель ещё не завершил регистрацию.'); return}
      if (!value('reason')) return
      add(value('reason'),Number(value('amount')),'manual',credited); go('staff','Баллы начислены.'); break
  }
})
document.addEventListener('input',event=>event.target.setCustomValidity?.(''))
reset()
