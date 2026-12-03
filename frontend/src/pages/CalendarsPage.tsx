import {
  Alert,
  Badge,
  Box,
  Button,
  Group,
  NumberInput,
  SegmentedControl,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core'
import { IconCalendarTime, IconRestore } from '@tabler/icons-react'
import { useEffect, useState } from 'react'

import { scheduleApi, type CalendarLine, type CalendarMonth, type Capacity, type CapacityGroup, type ProductionProgress } from '../api'
import { PageHeader, Section } from '../ui'

const num = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 })
const calendarDate = (iso: string) => new Date(iso + 'T00:00:00')
const monthName = (iso: string) => calendarDate(iso).toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' })
const dateLabel = (iso: string) => calendarDate(iso).toLocaleDateString('ru-RU')
const signed = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0, signDisplay: 'exceptZero' })

const WEEKDAY = ['вс', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб']
const SHIFT_BG = ['transparent', '#c3fae8', '#63e6be', '#20c997']

const localISO = (day: Date) => day.toLocaleDateString('sv-SE')
const demandFor = (g: CapacityGroup) =>
  g.need != null || g.open_orders ? (g.need ?? 0) + (g.open_orders ?? 0) : null

type ProgressGroup = ProductionProgress['groups'][number]
const formatOutput = (value: number | null, unit: string) => value == null ? '—' : num.format(value) + ' ' + unit

function ProgressRow({ group, complete, total = false }: { group: ProgressGroup; complete: boolean; total?: boolean }) {
  const { unit, actual, plan, received, month_plan, additional_shifts } = group
  const delta = complete && actual != null ? actual - plan : null
  return (
    <Table.Tr fw={total ? 700 : undefined} bg={total ? 'gray.1' : undefined}>
      <Table.Th scope="row">{group.group}</Table.Th>
      <Table.Td ta="right">{formatOutput(plan, unit)}</Table.Td>
      <Table.Td ta="right">{formatOutput(actual, unit)}</Table.Td>
      <Table.Td ta="right">{formatOutput(received, unit)}</Table.Td>
      <Table.Td ta="right" c={delta == null || delta === 0 ? undefined : delta < 0 ? 'red' : 'green'}>
        {delta == null ? '—' : signed.format(delta) + ' ' + unit}
      </Table.Td>
      <Table.Td ta="right">
        {complete && actual != null && plan > 0 ? num.format(100 * actual / plan) + '%' : '—'}
      </Table.Td>
      <Table.Td ta="right">{formatOutput(month_plan, unit)}</Table.Td>
      <Table.Td ta="right">{additional_shifts ?? '—'}</Table.Td>
    </Table.Tr>
  )
}

function progressTotals(groups: ProgressGroup[]): ProgressGroup[] {
  return [...new Set(groups.map((g) => g.unit))].map((unit) => {
    const sameUnit = groups.filter((g) => g.unit === unit)
    const sum = (field: 'actual' | 'received' | 'additional_shifts') =>
      sameUnit.every((g) => g[field] == null) ? null : sameUnit.reduce((acc, g) => acc + (g[field] ?? 0), 0)
    return {
      unit,
      stage: sameUnit[0].stage,
      group: 'Итого, ' + unit,
      plan: sameUnit.reduce((acc, g) => acc + g.plan, 0),
      month_plan: sameUnit.reduce((acc, g) => acc + g.month_plan, 0),
      actual: sum('actual'),
      received: sum('received'),
      additional_shifts: sum('additional_shifts'),
    }
  })
}

export default function CalendarsPage() {
  const today = new Date()
  const [month, setMonth] = useState(() => localISO(today).slice(0, 7))
  const [selectedDate, setSelectedDate] = useState('')
  const [stage, setStage] = useState<'2' | '1' | 'all'>('2')
  const [data, setData] = useState<CalendarMonth | null>(null)
  const [capacity, setCapacity] = useState<Capacity | null>(null)
  const [progress, setProgress] = useState<ProductionProgress | null>(null)
  const [months, setMonths] = useState('3')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)

  const firstDay = month + '-01'
  const lastDay = month + '-' + new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).getDate()
  const yesterday = localISO(new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1))
  const asOf = selectedDate || (yesterday < firstDay ? firstDay : yesterday > lastDay ? lastDay : yesterday)

  useEffect(() => {
    let active = true
    scheduleApi.month(month).then((value) => active && setData(value))
      .catch((e: Error) => active && setError(e.message))
    return () => { active = false }
  }, [month, revision])

  useEffect(() => {
    let active = true
    scheduleApi.capacity(month, Number(months)).then((value) => active && setCapacity(value))
      .catch((e: Error) => active && setError(e.message))
    return () => { active = false }
  }, [month, months, revision])

  useEffect(() => {
    let active = true
    scheduleApi.progress(asOf).then((value) => active && setProgress(value))
      .catch((e: Error) => active && setError(e.message))
    return () => { active = false }
  }, [asOf, revision])

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
      setRevision((value) => value + 1)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // клик — следующая сменность 0→1→2→3→0; Shift+клик — вернуть день к шаблону
  const onCell = (line: CalendarLine, idx: number, reset: boolean) => {
    const d = line.days[idx]
    const shifts = reset ? null : (d.shifts + 1) % 4
    act(() => scheduleApi.setDays([{ line_code: line.line_code, day: d.day, shifts }]))
  }

  const visible = (row: { stage: number }) => stage === 'all' || String(row.stage) === stage
  const lines = (data?.lines ?? []).filter(visible)
  const groups = (capacity?.groups ?? []).filter(visible)
  const totalUnits = [...new Set(groups.map((g) => g.unit))]
  const progressGroups = (progress?.groups ?? []).filter(visible)

  return (
    <Stack>
      <PageHeader
        title="Календари линий"
        icon={<IconCalendarTime size={24} />}
        description="Шаблон линии — «5/2» (смены в рабочие дни производственного календаря РФ) или «24/7». Любой день можно поменять вручную: клик по клетке — следующая сменность (0 → 1 → 2 → 3), Shift+клик — вернуть к шаблону. После изменения график перепланируется."
      />
      <Group align="flex-end">
        <TextInput
          label="Месяц"
          type="month"
          value={month}
          onChange={(e) => {
            if (!e.currentTarget.value) return
            setMonth(e.currentTarget.value)
            setSelectedDate('')
          }}
          w={180}
        />
        <SegmentedControl
          value={stage}
          onChange={(v) => setStage(v as '2' | '1' | 'all')}
          data={[
            { value: '2', label: '2 ступень' },
            { value: '1', label: '1 ступень' },
            { value: 'all', label: 'Все линии' },
          ]}
        />
        <Button
          variant="default"
          leftSection={<IconRestore size={16} />}
          loading={busy}
          onClick={() => act(() => scheduleApi.resetMonth(month))}
        >
          Сбросить ручные правки месяца
        </Button>
      </Group>
      {error && <Alert color="red">{error}</Alert>}

      {capacity?.months[0] === firstDay && (
        <Section
          title="Сколько выпустят группы линий при таком графике"
          description={`Часы работы по календарю × норма линии. Доступная мощность — с ${dateLabel(capacity.from)}.${
            capacity.horizon_months
              ? ` Предстоит выпустить = остаток открытых этапов + потребность к фасовке из последнего расчёта на ${capacity.horizon_months} мес. — сравнивайте с мощностью за тот же срок.`
              : ''
          }`}
          actions={
            <SegmentedControl
              size="xs"
              value={months}
              onChange={setMonths}
              data={[
                { value: '1', label: '1 мес.' },
                { value: '3', label: '3 мес.' },
                { value: '6', label: '6 мес.' },
              ]}
            />
          }
        >
          <Box style={{ overflowX: 'auto' }}>
            <Table fz="sm" stickyHeader={false}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Группа линий</Table.Th>
                  {capacity.months.map((m) => (
                    <Table.Th key={m} ta="right" style={{ textTransform: 'capitalize' }}>
                      {monthName(m)}
                    </Table.Th>
                  ))}
                  <Table.Th ta="right">Итого</Table.Th>
                  <Table.Th ta="right">Предстоит выпустить</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {groups.map((g) => {
                    const demand = demandFor(g)
                    const load = demand != null && g.total ? demand / g.total : null
                    return (
                      <Table.Tr key={g.group}>
                        <Table.Td>
                          <Text size="sm" fw={600}>
                            {g.group}
                          </Text>
                          <Text size="xs" c="dimmed">
                            {g.lines.join(', ')}
                          </Text>
                        </Table.Td>
                        {g.months.map((m) => (
                          <Table.Td key={m.month} ta="right">
                            <Text size="sm" fw={500}>
                              {num.format(m.output)} {g.unit}
                            </Text>
                            <Text size="xs" c="dimmed">
                              {num.format(m.hours)} ч
                            </Text>
                          </Table.Td>
                        ))}
                        <Table.Td ta="right">
                          <Text size="sm" fw={700}>
                            {num.format(g.total)} {g.unit}
                          </Text>
                          <Text size="xs" c="dimmed">
                            {num.format(g.total_hours)} ч
                          </Text>
                        </Table.Td>
                        <Table.Td ta="right">
                          {demand != null ? (
                            <>
                              <Text size="sm">
                                {num.format(demand)} {g.unit}
                              </Text>
                              <Text size="xs" c="dimmed">
                                этапы {num.format(g.open_orders ?? 0)} + к фасовке {num.format(g.need ?? 0)}
                              </Text>
                              {load != null && (
                                <Badge size="sm" mt={2} color={load <= 0.8 ? 'brand' : load <= 1 ? 'yellow' : 'red'}>
                                  загрузка {Math.round(load * 100)}%
                                </Badge>
                              )}
                            </>
                          ) : (
                            <Text size="xs" c="dimmed">
                              —
                            </Text>
                          )}
                        </Table.Td>
                      </Table.Tr>
                    )
                  })}
              </Table.Tbody>
              <Table.Tfoot>
                {totalUnits.map((unit) => {
                  const sameUnit = groups.filter((g) => g.unit === unit)
                  const demand = sameUnit.map(demandFor).filter((value) => value != null)
                  return (
                    <Table.Tr key={unit}>
                      <Table.Th>Итого, {unit}</Table.Th>
                      {capacity.months.map((m, index) => (
                        <Table.Th key={m} ta="right">
                          {num.format(sameUnit.reduce((sum, g) => sum + g.months[index].output, 0))} {unit}
                          <Text size="xs" c="dimmed">
                            {num.format(sameUnit.reduce((sum, g) => sum + g.months[index].hours, 0))} ч
                          </Text>
                        </Table.Th>
                      ))}
                      <Table.Th ta="right">
                        {num.format(sameUnit.reduce((sum, g) => sum + g.total, 0))} {unit}
                        <Text size="xs" c="dimmed">
                          {num.format(sameUnit.reduce((sum, g) => sum + g.total_hours, 0))} ч
                        </Text>
                      </Table.Th>
                      <Table.Th ta="right">
                        {demand.length ? num.format(demand.reduce((sum, value) => sum + value, 0)) + ' ' + unit : '—'}
                      </Table.Th>
                    </Table.Tr>
                  )
                })}
              </Table.Tfoot>
            </Table>
          </Box>
        </Section>
      )}

      <Section
        title="Выполнение плана производства"
        description="План — мощность по графику с начала месяца. Факт 2-й ступени — количество из отчёта 1С «Выпуск ГП»."
        actions={
          <TextInput
            label="Дата анализа"
            type="date"
            min={firstDay}
            max={lastDay}
            value={asOf}
            onChange={(e) => {
              const value = e.currentTarget.value
              if (value >= firstDay && value <= lastDay) setSelectedDate(value)
            }}
          />
        }
      >
        {progress?.as_of === asOf && (
          <Stack gap="xs">
            {stage !== '2' && <Text size="xs" c="dimmed">Факт выпуска 1-й ступени отсутствует в выгрузке 1С.</Text>}
            {stage !== '1' && (
              <>
                {progress.status === 'missing' && (
                  <Text size="sm" c="dimmed">Загрузите отчёт «Выпуск ГП» за выбранный месяц в разделе «Импорт из 1С».</Text>
                )}
                {progress.status === 'monthly' && (
                  <Text size="sm" c="dimmed">
                    Показан итог отчёта за {monthName(firstDay)}. Для отклонения на дату и расчёта доп. смен нужна выгрузка с разбивкой по дням.
                  </Text>
                )}
                {progress.fact_from && progress.fact_through && progress.snapshot_date && (
                  <Text size="xs" c="dimmed">
                    Факт за {dateLabel(progress.fact_from)} – {dateLabel(progress.fact_through)}, данные загружены {dateLabel(progress.snapshot_date)}.
                    {progress.status === 'partial' && ' Для расчёта отклонения и доп. смен нужен факт за весь период анализа.'}
                  </Text>
                )}
                {progress.report_total != null && (
                  <Text size="sm" fw={600}>Всего по отчёту «Выпуск ГП» — {num.format(progress.report_total)} шт.</Text>
                )}
                {progress.status !== 'missing' && (
                  <Text size="xs" c="dimmed">
                    {progress.receipt_through
                      ? `Приход на склад ГП по ${dateLabel(progress.receipt_through)} включительно. В него могут входить партии, выпущенные ранее.`
                      : 'Для сравнения со складом загрузите «Приход-расход ГП» вместе с отчётом «Выпуск ГП».'}
                  </Text>
                )}
                {progress.unassigned > 0 && (
                  <Text size="sm" c="orange">{num.format(progress.unassigned)} шт. выпуска без группы линий.</Text>
                )}
              </>
            )}
            <Box style={{ overflowX: 'auto' }}>
              <Table fz="sm" stickyHeader={false}>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Группа линий</Table.Th>
                    <Table.Th ta="right">План на дату</Table.Th>
                    <Table.Th ta="right">{progress.status === 'monthly' ? 'Факт по месяцу' : 'Факт'}</Table.Th>
                    <Table.Th ta="right">Приход на склад ГП</Table.Th>
                    <Table.Th ta="right">Отклонение</Table.Th>
                    <Table.Th ta="right">Выполнение</Table.Th>
                    <Table.Th ta="right">План месяца</Table.Th>
                    <Table.Th ta="right">Доп. смены</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {progressGroups.map((g) => <ProgressRow key={g.group} group={g} complete={progress.status === 'complete'} />)}
                </Table.Tbody>
                <Table.Tfoot>
                  {progressTotals(progressGroups).map((g) => (
                    <ProgressRow key={g.unit} group={g} complete={progress.status === 'complete'} total />
                  ))}
                </Table.Tfoot>
              </Table>
            </Box>
            {stage !== '1' && (
              <Text size="xs" c="dimmed">
                Доп. смены — оценка для покрытия отставания по норме самой производительной линии группы.
                При добавлении смен вручную проверьте свободные дни и потребность в персонале ниже.
              </Text>
            )}
          </Stack>
        )}
      </Section>

      {data?.month === firstDay && (
        <Section p={0}>
          <Box style={{ overflowX: 'auto' }}>
            <Table withColumnBorders highlightOnHover={false} fz="xs" style={{ minWidth: 1100 }} stickyHeader={false}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th miw={150}>Линия</Table.Th>
                  <Table.Th miw={170}>Шаблон</Table.Th>
                  {data.days.map((d) => {
                    const dt = calendarDate(d.day)
                    return (
                      <Table.Th key={d.day} ta="center" p={2} bg={d.workday ? undefined : 'gray.1'}>
                        <div>{dt.getDate()}</div>
                        <Text size="10px" c="dimmed">
                          {WEEKDAY[dt.getDay()]}
                        </Text>
                      </Table.Th>
                    )
                  })}
                  <Table.Th ta="right">Часов</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {lines.map((line) => (
                  <Table.Tr key={line.line_code}>
                    <Table.Td>
                      <Text size="sm" fw={600}>
                        {line.title ?? line.line_code}
                      </Text>
                      <Text size="10px" c="dimmed">
                        {line.group}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Group gap={4} wrap="nowrap">
                        <Select
                          size="xs"
                          w={80}
                          data={['5/2', '24/7']}
                          value={line.mode}
                          allowDeselect={false}
                          onChange={(v) =>
                            v && act(() => scheduleApi.setTemplate(line.line_code, v, line.template_shifts))
                          }
                        />
                        <NumberInput
                          size="xs"
                          w={64}
                          min={0}
                          max={3}
                          value={line.template_shifts}
                          suffix=" см."
                          onChange={(v) => {
                            const n = Number(v)
                            if (n >= 0 && n <= 3 && n !== line.template_shifts)
                              act(() => scheduleApi.setTemplate(line.line_code, line.mode, n))
                          }}
                        />
                      </Group>
                    </Table.Td>
                    {line.days.map((d, idx) => (
                      <Tooltip
                        key={d.day}
                        label={`${dateLabel(d.day)}: ${d.shifts} см.${d.manual ? ` (вручную, по шаблону ${d.template})` : ''}${d.reason ? ` — ${d.reason}` : ''}`}
                        openDelay={400}
                      >
                        <Table.Td
                          p={0}
                          ta="center"
                          style={{
                            cursor: 'pointer',
                            background: SHIFT_BG[d.shifts],
                            outline: d.manual ? '2px solid #fd7e14' : undefined,
                            outlineOffset: -2,
                            minWidth: 26,
                            height: 30,
                          }}
                          onClick={(e) => onCell(line, idx, e.shiftKey)}
                        >
                          {d.shifts || ''}
                        </Table.Td>
                      </Tooltip>
                    ))}
                    <Table.Td ta="right">{line.hours}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
              <Table.Tfoot>
                <Table.Tr>
                  <Table.Th colSpan={2}>Потребность в персонале, чел.-смен</Table.Th>
                  {data.days.map((d, index) => {
                    const workers = lines.reduce((sum, line) => sum + line.workers * line.days[index].shifts, 0)
                    const setters = lines.reduce((sum, line) => sum + line.setters * line.days[index].shifts, 0)
                    return (
                      <Tooltip key={d.day} label={`Рабочие: ${workers}, наладчики: ${setters} чел.-смен`}>
                        <Table.Th ta="center" p={2} bg={d.workday ? undefined : 'gray.1'}>
                          {workers + setters}
                        </Table.Th>
                      </Tooltip>
                    )
                  })}
                  <Table.Td />
                </Table.Tr>
              </Table.Tfoot>
            </Table>
          </Box>
        </Section>
      )}
      <Text size="xs" c="dimmed">
        Оранжевая рамка — день изменён вручную. Серый столбец — выходной или праздник по производственному календарю.
      </Text>
    </Stack>
  )
}
