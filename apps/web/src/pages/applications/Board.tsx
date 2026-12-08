import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  pointerWithin,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type Announcements,
  type CollisionDetection,
  type DragEndEvent,
  type KeyboardCoordinateGetter,
  type ScreenReaderInstructions,
} from '@dnd-kit/core'
import { GripVertical } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { ApplicationStatusValue } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { closedStatuses, formatRelative, openColumns, roleLabel, statusLabel, type ApplicationSummary } from '@/lib/applications'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import { ChannelIcons, FollowUpBadge, StatusSelect } from '@/pages/applications/parts'

type Board = Schemas['Board']

const dropId = (status: ApplicationStatusValue) => `status:${status}`
const statusFromDropId = (id: string | number) => String(id).replace(/^status:/, '') as ApplicationStatusValue

const instructions: ScreenReaderInstructions = {
  draggable:
    'To pick up an application, press Space. Use the arrow keys to move it to another status column. Press Space again to drop it, or Escape to cancel. You can also change the status with the status menu on each card.',
}

/** Collision: pointer position first (mouse/touch), column centres for keyboard moves. */
const collision: CollisionDetection = (args) => {
  const hits = pointerWithin(args)
  return hits.length > 0 ? hits : closestCenter(args)
}

/**
 * Keyboard moves jump to the neighbouring status drop zone (in reading order) instead of
 * nudging by pixels, so every status is reachable without a pointer.
 */
const coordinateGetter: KeyboardCoordinateGetter = (event, { context: { droppableContainers, droppableRects, collisionRect }, currentCoordinates }) => {
  const forward = event.code === 'ArrowRight' || event.code === 'ArrowDown'
  const backward = event.code === 'ArrowLeft' || event.code === 'ArrowUp'
  if (!forward && !backward) return undefined
  event.preventDefault()
  if (!collisionRect) return undefined

  const zones = droppableContainers
    .getEnabled()
    .map((container) => ({ rect: droppableRects.get(container.id), order: Number(container.data.current?.order ?? 0) }))
    .filter((zone): zone is { rect: NonNullable<typeof zone.rect>; order: number } => zone.rect !== undefined)
    .sort((a, b) => a.order - b.order)
  if (zones.length === 0) return undefined

  const centre = (rect: { left: number; top: number; width: number; height: number }) => ({
    x: rect.left + rect.width / 2,
    y: rect.top + rect.height / 2,
  })
  const here = centre(collisionRect)
  let current = 0
  let best = Infinity
  zones.forEach((zone, index) => {
    const c = centre(zone.rect)
    const distance = Math.hypot(c.x - here.x, c.y - here.y)
    if (distance < best) {
      best = distance
      current = index
    }
  })
  const target = zones[Math.min(zones.length - 1, Math.max(0, current + (forward ? 1 : -1)))]
  const t = centre(target.rect)
  return { x: currentCoordinates.x + (t.x - here.x), y: currentCoordinates.y + (t.y - here.y) }
}

function CardBody({ app }: { app: ApplicationSummary }) {
  return (
    <>
      <p className="truncate text-sm font-medium">{app.company.name}</p>
      <p className="truncate text-meta text-muted-foreground">{roleLabel(app)}</p>
      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
        <ChannelIcons values={app.channels} />
        <span className="text-meta text-muted-foreground" title={formatDateTime(app.last_activity_at)}>
          {formatRelative(app.last_activity_at)}
        </span>
      </div>
    </>
  )
}

type CardProps = {
  app: ApplicationSummary
  onOpen: (app: ApplicationSummary) => void
  onMove: (app: ApplicationSummary, status: ApplicationStatusValue) => void
}

function Card({ app, onOpen, onMove }: CardProps) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: app.id, data: { app } })
  return (
    <li
      ref={setNodeRef}
      className={cn('rounded-md border border-border bg-background p-2 shadow-sm', isDragging && 'opacity-40')}
    >
      <div className="flex items-start gap-1">
        <button
          type="button"
          {...attributes}
          {...listeners}
          aria-label={`Move ${app.company.name}`}
          className="-ml-1 mt-0.5 grid size-6 shrink-0 cursor-grab touch-none place-items-center rounded-sm text-muted-foreground hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <GripVertical className="size-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={() => onOpen(app)}
          aria-label={`Open ${app.company.name}, ${roleLabel(app)}`}
          className="min-w-0 flex-1 rounded-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <CardBody app={app} />
        </button>
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        <FollowUpBadge due={app.follow_up_due} />
        <StatusSelect value={app.status} name={app.company.name} onChange={(status) => onMove(app, status)} className="ml-auto h-6 w-auto px-1 text-meta" />
      </div>
    </li>
  )
}

type ZoneProps = {
  status: ApplicationStatusValue
  order: number
  count: number
  items: ApplicationSummary[]
  compactHeading?: boolean
  onOpen: CardProps['onOpen']
  onMove: CardProps['onMove']
}

function Zone({ status, order, count, items, compactHeading, onOpen, onMove }: ZoneProps) {
  const { setNodeRef, isOver } = useDroppable({ id: dropId(status), data: { order, status } })
  const label = statusLabel(status)
  return (
    <section
      ref={setNodeRef}
      aria-label={`${label}, ${count} application${count === 1 ? '' : 's'}`}
      className={cn('flex min-h-24 flex-col rounded-lg bg-surface p-2', isOver && 'ring-2 ring-ring')}
    >
      <h3 className={cn('mb-2 flex items-center justify-between px-1 font-medium', compactHeading ? 'text-meta' : 'text-sm')}>
        {label}
        <span className="text-meta font-normal text-muted-foreground">{count}</span>
      </h3>
      {items.length === 0 ? (
        <p className="px-1 py-3 text-meta text-muted-foreground">Nothing here.</p>
      ) : (
        <ul className="space-y-2">
          {items.map((app) => (
            <Card key={app.id} app={app} onOpen={onOpen} onMove={onMove} />
          ))}
        </ul>
      )}
      {count > items.length && (
        <p className="mt-2 px-1 text-meta text-muted-foreground">
          Showing {items.length} of {count}. Use the table view to see all.
        </p>
      )}
    </section>
  )
}

type BoardViewProps = {
  board: Board
  onOpen: (app: ApplicationSummary) => void
  onMove: (app: ApplicationSummary, status: ApplicationStatusValue) => void
}

export function BoardView({ board, onOpen, onMove }: BoardViewProps) {
  const [active, setActive] = useState<ApplicationSummary | null>(null)
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter }),
  )

  const byStatus = useMemo(() => new Map(board.columns.map((column) => [column.status, column])), [board])
  const column = (status: ApplicationStatusValue) => byStatus.get(status) ?? { status, count: 0, items: [] }
  const all = useMemo(() => new Map(board.columns.flatMap((c) => c.items).map((app) => [app.id, app])), [board])

  const closedCount = closedStatuses.reduce((sum, status) => sum + column(status).count, 0)

  const nameOf = (id: string | number) => {
    const app = all.get(String(id))
    return app ? `${app.company.name}, ${roleLabel(app)}` : 'Application'
  }
  const countIn = (status: ApplicationStatusValue) => column(status).count

  const announcements: Announcements = {
    onDragStart: ({ active }) => {
      const app = all.get(String(active.id))
      return `Picked up ${nameOf(active.id)}. It is currently in ${app ? statusLabel(app.status) : 'its column'}.`
    },
    onDragOver: ({ active, over }) => {
      if (!over) return `${nameOf(active.id)} is not over a status column.`
      const target = statusFromDropId(over.id)
      // Still over its own column right after pick-up: keep the pick-up message.
      if (all.get(String(active.id))?.status === target) return undefined
      return `${nameOf(active.id)} is over ${statusLabel(target)}.`
    },
    onDragEnd: ({ active, over }) => {
      if (!over) return `${nameOf(active.id)} was dropped outside a status column. Nothing changed.`
      const status = statusFromDropId(over.id)
      return `Moved ${nameOf(active.id)} to ${statusLabel(status)}. ${countIn(status) + 1} in that column.`
    },
    onDragCancel: ({ active }) => `Move cancelled. ${nameOf(active.id)} stays where it was.`,
  }

  const onDragEnd = ({ active, over }: DragEndEvent) => {
    setActive(null)
    const app = all.get(String(active.id))
    if (app && over) onMove(app, statusFromDropId(over.id))
  }

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={collision}
      accessibility={{ announcements, screenReaderInstructions: instructions }}
      onDragStart={({ active }) => setActive(all.get(String(active.id)) ?? null)}
      onDragEnd={onDragEnd}
      onDragCancel={() => setActive(null)}
    >
      <div className="grid gap-3 overflow-x-auto pb-2 [grid-template-columns:repeat(6,minmax(14rem,1fr))_minmax(14rem,1.1fr)]">
        {openColumns.map((status, index) => (
          <Zone
            key={status}
            status={status}
            order={index}
            count={column(status).count}
            items={column(status).items}
            onOpen={onOpen}
            onMove={onMove}
          />
        ))}
        <section aria-label={`Closed statuses, ${closedCount} applications`} className="flex flex-col gap-2 rounded-lg border border-dashed border-border p-2">
          <h3 className="flex items-center justify-between px-1 text-sm font-medium">
            Closed <span className="text-meta font-normal text-muted-foreground">{closedCount}</span>
          </h3>
          {closedStatuses.map((status, index) => (
            <Zone
              key={status}
              status={status}
              order={openColumns.length + index}
              count={column(status).count}
              items={column(status).items}
              compactHeading
              onOpen={onOpen}
              onMove={onMove}
            />
          ))}
        </section>
      </div>
      <DragOverlay>
        {active && (
          <div className="w-56 rounded-md border border-border-strong bg-background p-2 shadow-overlay">
            <CardBody app={active} />
          </div>
        )}
      </DragOverlay>
    </DndContext>
  )
}
