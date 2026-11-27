export const roles = {
  participant: 'Участник',
  volunteer: 'Волонтёр',
  organizer: 'Организатор',
  admin: 'Админ',
}
export type Role = keyof typeof roles
export const sections = {
  team: ['Команда', 'Организаторы и волонтёры форума.'],
  wallet: ['Баллы', 'Здесь появятся ваш баланс и история начислений.'],
  program: ['Программа', 'Здесь появится расписание форума.'],
  top: ['Топ-10', 'Здесь появятся места и баллы участников.'],
  help: ['Помощь', 'На мероприятии с вопросами о получении баллов можно обратиться к волонтёру.'],
  questions: ['Вопросы', 'Вопросы участников и ответы команды форума.'],
  scan: ['Сканер', 'Открыть QR пункта выдачи.'],
  qr: ['QR-коды', 'Коды и окна выдачи.'],
  points: ['Пункты', 'Здесь появятся пункты выдачи и QR для показа.'],
  overview: ['Обзор', 'Здесь будут доступны служебные действия.'],
  posts: ['Заявки', 'Здесь появятся публикации для проверки.'],
  ranking: ['Рейтинг', 'Здесь появится полный рейтинг участников.'],
  statistics: ['Статистика', 'Участники с действующим начислением по каждому пункту.'],
  finals: ['Итоги', 'Зафиксированный топ-10 форума.'],
  operations: ['Операции', 'Здесь появится список операций с баллами.'],
}
type Section = keyof typeof sections
const staff: Section[] = [
  'overview',
  'program',
  'points',
  'qr',
  'posts',
  'questions',
  'ranking',
  'statistics',
  'operations',
  'finals',
  'team',
]
export const menus: Record<Role, Section[]> = {
  participant: ['wallet', 'scan', 'program', 'top', 'finals', 'help'],
  volunteer: ['points', 'team'],
  organizer: staff,
  admin: staff,
}
