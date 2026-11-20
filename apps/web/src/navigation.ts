export const roles = { participant: 'Участник', volunteer: 'Волонтёр', organizer: 'Организатор', admin: 'Админ' }
export type Role = keyof typeof roles
export const sections = {
  wallet: ['Баллы', 'Здесь появятся ваш баланс и история начислений.'],
  program: ['Программа', 'Здесь появится расписание форума.'],
  top: ['Топ-10', 'Здесь появятся места и баллы участников.'],
  help: ['Помощь', 'На мероприятии с вопросами о получении баллов можно обратиться к волонтёру.'],
  points: ['Пункты', 'Здесь появятся пункты выдачи и QR для показа.'],
  overview: ['Обзор', 'Здесь будут доступны служебные действия.'],
  posts: ['Заявки', 'Здесь появятся публикации для проверки.'],
  ranking: ['Рейтинг', 'Здесь появится полный рейтинг участников.'],
  operations: ['Операции', 'Здесь появится список операций с баллами.'],
}
type Section = keyof typeof sections
const staff: Section[] = ['overview', 'program', 'points', 'posts', 'ranking']
export const menus: Record<Role, Section[]> = {
  participant: ['wallet', 'program', 'top', 'help'], volunteer: ['points'],
  organizer: staff, admin: [...staff, 'operations'],
}
