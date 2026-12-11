import { Alert, Badge, Button, Drawer, Group, Loader, Pagination, Select, SimpleGrid, Stack, Table, Tabs, Text, TextInput } from '@mantine/core'
import { IconBook, IconRefresh, IconSearch } from '@tabler/icons-react'
import { useEffect, useMemo, useState } from 'react'

import { api, type Catalogue, type CatalogueDetail, type CatalogueItem } from '../api'
import { PageHeader, Section, StatCard } from '../ui'

const labels: Record<string, string> = {
  name: 'Наименование', abc: 'ABC', mass_g: 'Масса, г', line_group: 'Группа линий',
  form: 'Форма', kind: 'Вид продукции', gtin: 'GTIN', nfp: 'НФП', nfp_source: 'Источник НФП',
  purpose: 'Назначение', printed_material: 'Печатный материал', in_scope: 'В контуре планирования',
  spec: 'Спецификация', spec_method: 'Метод сопоставления', spec_score: 'Оценка сопоставления',
  spec_needs_confirmation: 'Нужно подтверждение спецификации', min_series: 'Минимальная серия, шт.',
  max_series: 'Максимальная серия, шт.', stm: 'СТМ', status: 'Статус', version: 'Версия',
  component: 'Компонент', component_kind: 'Вид компонента', characteristic: 'Характеристика',
  qty_per_1000: 'Норма на 1 000', is_effective: 'Используется в расчёте', analogs: 'Аналоги',
  warehouse: 'Склад', series: 'Серия', expiry: 'Годен до', packing_allowed: 'Разрешена фасовка',
  on_hand: 'В наличии', reserved: 'Резерв', to_ship: 'К отгрузке', available: 'Доступно', is_defect: 'Брак',
  production_date: 'Дата производства', shelf_life_months: 'Срок годности, мес.', brand: 'Бренд',
  qty: 'Количество', residual_pct: 'Остаточный срок, %', report_date: 'Дата отчёта',
  month: 'Месяц', amount: 'Сумма', source: 'Источник', number: 'Номер', stage: 'Ступень',
  qty_plan: 'План', qty_done: 'Выпущено', line_1c: 'Линия в 1С', line_code: 'Линия',
  started_at: 'Начало', doc_date: 'Дата документа', nfp_characteristic: 'Характеристика НФП',
  received: 'Оприходовано', in_transit: 'Не оприходовано', severity: 'Уровень', area: 'Область', message: 'Замечание',
}
const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 4 })
function value(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'boolean') return v ? 'Да' : 'Нет'
  if (typeof v === 'number') return number.format(v)
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function Records({ rows }: { rows: Record<string, unknown>[] }) {
  if (!rows.length) return <Text c="dimmed" py="md">Данных в этой загрузке нет.</Text>
  const keys = [...new Set(rows.flatMap(Object.keys))].filter(k => k !== 'id' && k !== 'item')
  return <Table.ScrollContainer minWidth={900}>
    <Table striped highlightOnHover withColumnBorders stickyHeader={false} stickyHeaderOffset={0}>
      <Table.Thead><Table.Tr>{keys.map(k => <Table.Th key={k}>{labels[k] ?? k}</Table.Th>)}</Table.Tr></Table.Thead>
      <Table.Tbody>{rows.map((row, i) => <Table.Tr key={String(row.id ?? i)}>
        {keys.map(k => <Table.Td key={k} style={{ minWidth: 120 }}>{value(row[k])}</Table.Td>)}
      </Table.Tr>)}</Table.Tbody>
    </Table>
  </Table.ScrollContainer>
}

function ItemCard({ id }: { id: number }) {
  const [detail, setDetail] = useState<CatalogueDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let active = true
    api.catalogueItem(id).then(d => { if (active) setDetail(d) })
      .catch((e: Error) => { if (active) setError(e.message) })
    return () => { active = false }
  }, [id])
  if (error) return <Alert color="red">{error}</Alert>
  if (!detail) return <Loader />
  const groups = [
    ['specification', 'Спецификация'], ['stock', 'Остатки ГП'], ['lots', 'Серии ГП'],
    ['sales', 'План продаж'], ['orders', 'Заказы'], ['releases', 'Выпуск'], ['issues', 'Замечания'],
  ] as const
  return <Stack>
    <Text fw={700} size="lg">{detail.item.name}</Text>
    <Tabs defaultValue="main">
      <Tabs.List><Tabs.Tab value="main">Основные сведения</Tabs.Tab>
        {groups.map(([key, title]) => <Tabs.Tab key={key} value={key}>{title} ({detail[key].length})</Tabs.Tab>)}
      </Tabs.List>
      <Tabs.Panel value="main" pt="md">
        <Table striped stickyHeader={false} stickyHeaderOffset={0}><Table.Tbody>
          {Object.entries(detail.item).filter(([k]) => k !== 'id').map(([key, v]) => <Table.Tr key={key}>
            <Table.Th w="35%">{labels[key] ?? key}</Table.Th><Table.Td>{value(v)}</Table.Td>
          </Table.Tr>)}
        </Table.Tbody></Table>
      </Tabs.Panel>
      {groups.map(([key]) => <Tabs.Panel key={key} value={key} pt="md">
        {key === 'specification' && <Text size="sm" c="dimmed" mb="sm">Все загруженные версии. Признак «Используется в расчёте» отмечает действующие нормы.</Text>}
        {key === 'stock' && <Text size="sm" c="dimmed" mb="sm">Строки остатков ГП из загрузки, включая брак и резервы. Единица количества — шт.</Text>}
        <Records rows={detail[key]} />
      </Tabs.Panel>)}
    </Tabs>
  </Stack>
}

export default function ItemsPage() {
  const [data, setData] = useState<Catalogue | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')
  const [group, setGroup] = useState<string | null>(null)
  const [abc, setAbc] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<CatalogueItem | null>(null)
  const load = () => {
    setLoading(true)
    setError(null)
    api.catalogue().then(d => { setData(d); setPage(1); setSelected(null) })
      .catch((e: Error) => setError(e.message)).finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [])
  const items = data?.items
  const rows = useMemo(() => (items ?? []).filter(i => {
    const text = query.trim().toLocaleLowerCase('ru-RU')
    return (!text || Object.values(i).some(v => typeof v === 'string' && v.toLocaleLowerCase('ru-RU').includes(text)))
      && (!group || i.line_group === group) && (!abc || i.abc === abc)
      && (!status || (status === 'scope' ? i.in_scope : status === 'excluded' ? !i.in_scope
        : status === 'stm' ? i.stm : status === 'missing' ? !i.spec : i.spec_needs_confirmation))
  }), [items, query, group, abc, status])
  const pages = Math.max(1, Math.ceil(rows.length / 30))
  const currentPage = Math.min(page, pages)
  return <Stack>
    <PageHeader title="Номенклатура" icon={<IconBook size={24} />}
      description="Справочник актуальных позиций из последней загрузки actual_items.xlsx. Нажмите на позицию, чтобы открыть все сведения."
      actions={<Button variant="default" leftSection={<IconRefresh size={16} />} onClick={load} loading={loading}>Обновить</Button>} />
    {error && <Alert color="red">{error}</Alert>}
    {loading && <Loader />}
    {!loading && data && <>
      {!data.snapshot ? <Alert>Сначала загрузите данные в разделе «Импорт из 1С».</Alert> : <>
        <Text size="sm" c="dimmed">Загрузка №{data.snapshot.id} от {new Date(data.snapshot.created_at).toLocaleString('ru-RU')}.
          {' '}Данные отражают состояние загруженных файлов.</Text>
        <SimpleGrid cols={{ base: 2, md: 4 }}>
          <StatCard label="Всего позиций" value={data.items.length} />
          <StatCard label="В планировании" value={data.items.filter(i => i.in_scope).length} />
          <StatCard label="СТМ" value={data.items.filter(i => i.stm).length} />
          <StatCard label="Проверить спецификацию" value={data.items.filter(i => !i.spec || i.spec_needs_confirmation).length} color="orange" />
        </SimpleGrid>
        <Section>
          <Group align="end" mb="md">
            <TextInput label="Поиск по всем сведениям" placeholder="Название, GTIN, НФП, материал…" leftSection={<IconSearch size={16} />}
              value={query} onChange={e => { setQuery(e.currentTarget.value); setPage(1) }} style={{ flex: 1, minWidth: 230 }} />
            <Select label="Группа линий" clearable searchable data={[...new Set(data.items.map(i => i.line_group).filter((v): v is string => !!v))].sort()}
              value={group} onChange={v => { setGroup(v); setPage(1) }} />
            <Select label="ABC" clearable data={[...new Set(data.items.map(i => i.abc))].sort()} value={abc} onChange={v => { setAbc(v); setPage(1) }} w={100} />
            <Select label="Статус" clearable value={status} onChange={v => { setStatus(v); setPage(1) }} data={[
              { value: 'scope', label: 'В планировании' }, { value: 'excluded', label: 'Вне планирования' },
              { value: 'stm', label: 'СТМ' }, { value: 'missing', label: 'Нет спецификации' }, { value: 'confirm', label: 'Нужно подтверждение' },
            ]} />
          </Group>
          <Text size="sm" mb="sm">Найдено: {rows.length}</Text>
          <Table.ScrollContainer minWidth={1250}>
            <Table striped highlightOnHover>
              <Table.Thead><Table.Tr>{['Наименование', 'ABC', 'Группа линий', 'Форма / вид', 'Масса, г', 'GTIN', 'НФП', 'Серия, шт. (мин. / макс.)', 'Спецификация'].map(h => <Table.Th key={h}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
              <Table.Tbody>{rows.slice((currentPage - 1) * 30, currentPage * 30).map(i => <Table.Tr key={i.id}>
                <Table.Td miw={280}><Button variant="subtle" h="auto" p={0} styles={{ label: { whiteSpace: 'normal', textAlign: 'left' } }} onClick={() => setSelected(i)}>{i.name}</Button>
                  <Group gap={4} mt={4}>{i.stm && <Badge size="xs">СТМ</Badge>}{!i.in_scope && <Badge size="xs" color="gray">Вне планирования</Badge>}</Group>
                </Table.Td>
                <Table.Td>{i.abc}</Table.Td><Table.Td>{value(i.line_group)}</Table.Td>
                <Table.Td>{value(i.form)} / {value(i.kind)}</Table.Td><Table.Td>{value(i.mass_g)}</Table.Td>
                <Table.Td>{value(i.gtin)}</Table.Td><Table.Td>{value(i.nfp)}</Table.Td>
                <Table.Td>{value(i.min_series)} / {value(i.max_series)}</Table.Td>
                <Table.Td><Text size="sm">{value(i.spec)}</Text>{(!i.spec || i.spec_needs_confirmation) && <Badge color="orange" size="xs">Требует проверки</Badge>}</Table.Td>
              </Table.Tr>)}</Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {!rows.length && <Text c="dimmed" py="lg">Позиций по выбранным условиям нет.</Text>}
          {pages > 1 && <Pagination mt="md" total={pages} value={currentPage} onChange={setPage} />}
        </Section>
      </>}
    </>}
    <Drawer opened={!!selected} onClose={() => setSelected(null)} title="Карточка номенклатуры" size="85%">
      {selected && <ItemCard key={selected.id} id={selected.id} />}
    </Drawer>
  </Stack>
}
