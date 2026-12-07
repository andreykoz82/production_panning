import { Alert, Badge, Button, Group, Modal, NumberInput, Stack, Table, Text } from '@mantine/core'
import { IconSettingsCog } from '@tabler/icons-react'
import { useEffect, useState } from 'react'

import { api, type Line } from '../api'
import { PageHeader, Section } from '../ui'

const fmt = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 })

export default function LinesPage() {
  const [lines, setLines] = useState<Line[]>([])
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<Line | null>(null)
  const [capacity, setCapacity] = useState<number | string>('')
  const [setters, setSetters] = useState<number | string>('')
  const [workers, setWorkers] = useState<number | string>('')
  const [batch, setBatch] = useState<number | string>('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api
      .lines()
      .then(setLines)
      .catch((e: Error) => setError(e.message))
  }, [])

  const open = (line: Line) => {
    setError(null)
    setCapacity(line.capacity)
    setSetters(line.setters)
    setWorkers(line.workers)
    setBatch(line.min_batch_override ?? '')
    setEditing(line)
  }

  const validCapacity = typeof capacity === 'number' && capacity >= 0.01 && capacity <= 2_147_483_647
  const validCount = (value: number | string) =>
    typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 2_147_483_647
  const validBatch = batch === '' || (validCount(batch) && Number(batch) > 0)

  const save = async (reset = false) => {
    if (!editing || saving) return
    if (!reset && (!validCapacity || !validCount(setters) || !validCount(workers) || !validBatch)) return
    setSaving(true)
    setError(null)
    try {
      const line = reset
        ? await api.resetLine(editing.code)
        : await api.setLine(editing.code, {
            capacity: Number(capacity), setters: Number(setters), workers: Number(workers),
            min_batch_override: batch === '' ? null : Number(batch),
          })
      setLines((current) => current.map((row) => row.code === line.code ? line : row))
      setEditing(null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Stack>
      <PageHeader
        title="Линии и мощности"
        icon={<IconSettingsCog size={24} />}
        description="Начальные нормы взяты из ТЗ. Ручные настройки действуют на все месяцы. В календарях мощность равна рабочим часам × выпуск в час, а потребность в персонале — числу смен × составу смены."
      />
      <Text size="sm" c="dimmed">
        На 1-й ступени норма уже указана в кг/ч. На 2-й ступени выпуск в час равен норме за смену, делённой на 8.
        Автоматическая минимальная партия 2-й ступени равна выпуску за 1 час переналадки. Если у продукта задана
        минимальная серия, расчёт потребности также учитывает это ограничение.
      </Text>
      {error && !editing && <Alert color="red">{error}</Alert>}
      <Section p={0}>
        <Table.ScrollContainer minWidth={900}>
        <Table stickyHeader={false}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Ступень</Table.Th>
              <Table.Th>Линия</Table.Th>
              <Table.Th>Группа</Table.Th>
              <Table.Th ta="right">Норма</Table.Th>
              <Table.Th ta="right">В час</Table.Th>
              <Table.Th ta="right">Мин. партия</Table.Th>
              <Table.Th ta="right">Наладчики / рабочие на смену</Table.Th>
              <Table.Th>Назначение</Table.Th>
              <Table.Th>Действия</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {lines.map((l) => (
              <Table.Tr key={l.code}>
                <Table.Td>
                  <Badge variant="light" color={l.stage === 1 ? 'grape' : 'teal'}>
                    {l.stage}
                  </Badge>
                </Table.Td>
                <Table.Td fw={600}>{l.code}</Table.Td>
                <Table.Td>{l.group}</Table.Td>
                <Table.Td ta="right">
                  {fmt.format(l.capacity)} {l.unit}
                </Table.Td>
                <Table.Td ta="right">{fmt.format(l.per_hour)} {l.stage === 1 ? 'кг/ч' : 'шт/ч'}</Table.Td>
                <Table.Td ta="right">{l.min_batch == null ? '—' : `${fmt.format(l.min_batch)} шт.`}</Table.Td>
                <Table.Td ta="right">
                  {l.setters} / {l.workers}
                </Table.Td>
                <Table.Td>{l.note}</Table.Td>
                <Table.Td>
                  <Button size="compact-xs" variant="subtle" onClick={() => open(l)} aria-label={`Изменить нормы ${l.code}`}>
                    Изменить
                  </Button>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        </Table.ScrollContainer>
      </Section>
      <Modal opened={editing != null} onClose={() => !saving && setEditing(null)} title={`Нормы линии ${editing?.code ?? ''}`}>
        {editing && (
          <form onSubmit={(event) => { event.preventDefault(); void save() }}>
            <Stack gap="sm">
              {error && <Alert color="red">{error}</Alert>}
              <NumberInput
                label={`Норма, ${editing.unit}`}
                description={editing.stage === 2 ? 'Выпуск за 8-часовую смену' : 'Выпуск за час работы'}
                value={capacity}
                onChange={setCapacity}
                min={0.01}
                max={2_147_483_647}
                decimalScale={2}
                required
                disabled={saving}
              />
              {editing.stage === 2 && (
                <NumberInput
                  label="Минимальная партия, шт."
                  description="Оставьте поле пустым для автоматического расчёта по выпуску за час"
                  placeholder="Автоматически"
                  value={batch}
                  onChange={setBatch}
                  min={1}
                  allowDecimal={false}
                  disabled={saving}
                />
              )}
              <NumberInput label="Наладчики на смену" value={setters} onChange={setSetters}
                min={0} allowDecimal={false} required disabled={saving} />
              <NumberInput label="Рабочие на смену" value={workers} onChange={setWorkers}
                min={0} allowDecimal={false} required disabled={saving} />
              <Group justify="space-between">
                <Button type="button" variant="subtle" disabled={saving || !editing.customized} onClick={() => save(true)}>
                  Вернуть исходные нормы
                </Button>
                <Button type="submit" loading={saving} disabled={!validCapacity || !validCount(setters) || !validCount(workers) || !validBatch}>
                  Сохранить
                </Button>
              </Group>
            </Stack>
          </form>
        )}
      </Modal>
    </Stack>
  )
}
