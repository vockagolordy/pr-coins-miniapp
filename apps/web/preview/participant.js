// Included only in the standalone design preview.
(program, rates) => {
  const profile = { id: 24, role: 'participant', full_name: 'Иванова Анна', registered_at: '2026-11-28T10:35:00+03:00' }
  const storageKey = 'prkit.participant-preview.v1'
  const questionsKey = storageKey + '.questions'
  const onDay = (date, time) => date + 'T' + time + ':00+03:00'
  const visit = rates.visit
  const demoSpeaker = 'Татьяна Пушкина'
  const schedule = program.map(({ rewards = [], ...entry }, index) => ({
    id: index + 1,
    speaker: null,
    description: '',
    date_only: false,
    ends_at: null,
    activities: rewards.map((kind, offset) => ({ id: index * 10 + offset + 1, kind, ...rates[kind] })),
    ...entry,
  }))
  const demoTalk = schedule.find((entry) => entry.speaker === demoSpeaker)
  const demoVisit = demoTalk?.activities.find((activity) => activity.kind === 'visit')
  const windows = [
    ['2026-11-28', '10:00', '17:00', '17:00'],
    ['2026-11-29', '10:00', '14:00', '14:00'],
    ['2026-12-01', '11:00', '13:00', '14:00'],
  ].map(([date, start, deadline, end]) => ({
    starts_at: onDay(date, start),
    story_ends_at: onDay(date, deadline),
    clip_ends_at: onDay(date, deadline),
    ends_at: onDay(date, end),
  }))
  const blanks = { kind: null, url: null, post_request_id: null, previous_id: null, activity_name_snapshot: null, reason: null, cancel_reason: null, cancelled_at: null }
  const initial = [
    { ...blanks, id: 3, source: 'post', kind: 'story', post_request_id: 2, amount: 1, status: 'pending', created_at: onDay('2026-11-28','12:20') },
    { ...blanks, id: 2, source: 'post', kind: 'clip', post_request_id: 1, amount: 5, status: 'completed', created_at: onDay('2026-11-28','12:15') },
    { ...blanks, id: 1, source: 'qr', activity_name_snapshot: 'Open-talk', amount: 10, status: 'completed', created_at: onDay('2026-11-28','12:10') },
  ]
  let rows = initial
  let questions = [{
    id: 1,
    question: 'Где проходит регистрация?',
    created_at: onDay('2026-11-28', '10:00'),
    answer: 'Регистрация проходит на первом этаже по адресу ул. Бухарестская, 22.',
    answered_at: onDay('2026-11-28', '10:05'),
    read: false,
  }]
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey))
    if (Array.isArray(saved) && saved.length && saved.every((row) => Number.isInteger(row?.id) && Number.isInteger(row?.amount))) rows = saved
  } catch { /* The preview still works without stored history. */ }
  try {
    const saved = JSON.parse(sessionStorage.getItem(questionsKey))
    if (Array.isArray(saved)) questions = saved
  } catch { /* The preview still works without stored questions. */ }
  function saveQuestions() {
    try { sessionStorage.setItem(questionsKey, JSON.stringify(questions)) } catch { /* In-memory mode. */ }
  }
  function add(fields) {
    const row = { ...blanks, id: rows[0].id + 1, created_at: onDay('2026-11-28','12:55'), ...fields }
    rows = [row, ...rows]
    try { sessionStorage.setItem(storageKey, JSON.stringify(rows)) } catch { /* In-memory mode. */ }
    return row
  }
  const balance = () => rows.reduce((sum, row) => sum + (row.status === 'completed' ? row.amount : 0), 0)
  const response = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': 'preview' } })
  const problem = (message, status = 404) => response({ detail: { message } }, status)
  function ranking() {
    const people = [['Мария В.', 40], ['Никита М.', 35], ['Ирина С.', 30], ['Михаил Л.', 25], ['Алина Р.', 20],
      ['Анна И.', balance()], ['Илья К.', 12], ['Лев Д.', 10], ['Вера А.', 6], ['Дина Т.', 5], ['Маша Б.', 0]]
      .map(([name, balance]) => ({ name, balance })).sort((a,b) => b.balance - a.balance)
    let place = 0
    const ranked = people.map((p, i) => {
      if (!i || p.balance !== people[i - 1].balance) place = i + 1
      return { ...p, place }
    })
    return { top: ranked.filter((p) => p.place <= 10), own: ranked.find((p) => p.name === 'Анна И.') }
  }
  function publicationId(raw, kind) {
    try {
      const url = new URL(raw)
      if (!['https:', 'http:'].includes(url.protocol) || !/^(?:(?:www|m)\.)?vk\.(?:com|ru)$/.test(url.host)) return null
      const target = (url.searchParams.get('z') || url.searchParams.get('w') || url.pathname.slice(1)).split('/')[0]
      const match = /^(clip|story)-?[1-9]\d*_[1-9]\d*$/.exec(target)
      return match?.[1] === kind ? target : null
    } catch { return null }
  }
  window.fetch = async (input, options = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url, 'https://preview.invalid')
    const path = url.pathname.replace(/^\/api\/v1/, '')
    if (options.signal?.aborted) throw options.signal.reason
    if ((options.method ?? 'GET') === 'GET') {
      if (path === '/health/ready') return response({ status: 'ready' })
      if (path === '/me') return response(profile)
      if (path === '/me/balance') return response({ balance: balance() })
      if (path === '/me/history') {
        const before = Number(url.searchParams.get('before_id')) || Infinity
        return response(rows.filter((row) => row.id < before).slice(0, Number(url.searchParams.get('limit')) || 25))
      }
      if (path === '/me/posts/windows') return response(windows)
      if (path === '/me/questions') {
        const before = Number(url.searchParams.get('before_id')) || Infinity
        const unread = url.searchParams.get('unread') === 'true'
        return response(questions.filter((item) => item.id < before && (!unread || (item.answer && !item.read)))
          .slice(0, Number(url.searchParams.get('limit')) || 25))
      }
      if (path === '/program') return response(schedule)
      if (path === '/me/ranking') return response(ranking())
      if (path === '/me/finals') return problem('Итоги ещё не объявлены.')
      if (path === '/qr/PRKIT26') return response({ code: 'PRKIT26', url: '?qr=PRKIT26', activity_id: demoVisit?.id,
        title: demoTalk?.title ?? visit.title, reward: visit.reward, status: 'open', starts_at: onDay('2026-11-28','12:45'), ends_at: onDay('2026-11-28','13:00') })
    }
    if (options.method === 'POST' && path === '/me/questions') {
      const { text } = JSON.parse(options.body)
      const question = {
        id: (questions[0]?.id ?? 0) + 1,
        question: text,
        created_at: onDay('2026-11-28', '12:55'),
        answer: null,
        answered_at: null,
        read: false,
      }
      questions = [question, ...questions]
      saveQuestions()
      return response({ id: question.id }, 201)
    }
    const read = /^\/me\/questions\/(\d+)\/read$/.exec(path)
    if (options.method === 'POST' && read) {
      const question = questions.find((item) => item.id === Number(read[1]) && item.answer)
      if (!question) return problem('Ответ не найден.')
      question.read = true
      saveQuestions()
      return new Response(null, { status: 204 })
    }
    if (options.method === 'POST' && path === '/qr/PRKIT26/claim') {
      const previous = rows.find((row) => row.previewCode === 'PRKIT26')
      const transaction = previous ?? add({ source: 'qr', previewCode: 'PRKIT26', status: 'completed', amount: visit.reward, activity_name_snapshot: demoTalk?.title ?? visit.title })
      return response({ outcome: previous ? 'already_awarded' : 'awarded', transaction, balance: balance() })
    }
    if (options.method === 'POST' && path === '/me/posts') {
      const { kind, url: link, previous_id } = JSON.parse(options.body)
      const key = publicationId(link, kind)
      if (!key) return problem('Укажите ссылку на выбранный тип публикации ВКонтакте.', 422)
      if (rows.some((row) => row.previewPublication === key)) return problem('Эта публикация уже есть в истории.', 409)
      const entry = add({ kind, source: 'post', url: link, amount: kind === 'clip' ? 5 : 1, previous_id: previous_id ?? null,
        status: 'pending', post_request_id: rows[0].id + 1, previewPublication: key })
      return response({ id: entry.post_request_id, status: entry.status, reward: entry.amount, reason: null }, 201)
    }
    return problem('Пункт не найден. Проверьте код и попробуйте ещё раз.')
  }
}
