import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
} from '@tanstack/react-table'
import { ArrowDown, ArrowUp, ArrowUpDown, Columns3, TriangleAlert } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { EmptyState } from '@/components/EmptyState'
import { cn } from '@/lib/utils'

type DataTableProps<T> = {
  columns: ColumnDef<T>[]
  data: T[]
  /** Accessible name of the table. */
  label: string
  isLoading?: boolean
  /** Message of the failure; renders the inline error panel. */
  error?: string | null
  /** Technical detail, collapsed by default. */
  errorDetail?: string
  onRetry?: () => void
  onRowClick?: (row: T) => void
  getRowId?: (row: T) => string
  /** Rendered when there is no data (and no error / loading). */
  empty?: ReactNode
  skeletonRows?: number
}

const ROW = 'h-9' // 36px compact rows

export function DataTable<T>({
  columns,
  data,
  label,
  isLoading,
  error,
  errorDetail,
  onRetry,
  onRowClick,
  getRowId,
  empty,
  skeletonRows = 5,
}: DataTableProps<T>) {
  const [sorting, setSorting] = useState<SortingState>([])
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({})

  // TanStack Table returns unmemoizable functions; React Compiler skips this component, which is fine.
  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({
    data,
    columns,
    getRowId,
    state: { sorting, columnVisibility },
    onSortingChange: setSorting,
    onColumnVisibilityChange: setColumnVisibility,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  })

  if (error) {
    return (
      <div role="alert" className="rounded-lg border border-border p-4">
        <p className="flex items-center gap-2 text-sm font-medium">
          <TriangleAlert className="size-4 text-tone-negative-foreground" aria-hidden="true" />
          {error}
        </p>
        {errorDetail && (
          <details className="mt-2 text-meta text-muted-foreground">
            <summary className="cursor-pointer">Technical detail</summary>
            <pre className="mt-1 whitespace-pre-wrap font-mono">{errorDetail}</pre>
          </details>
        )}
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="mt-3 h-8 rounded-md border border-border-strong px-3 text-sm font-medium hover:bg-surface-hover"
          >
            Retry
          </button>
        )}
      </div>
    )
  }

  if (!isLoading && data.length === 0) {
    return (
      <div className="rounded-lg border border-border">
        {empty ?? <EmptyState title="Nothing here yet" />}
      </div>
    )
  }

  const hideable = table.getAllLeafColumns().filter((column) => column.getCanHide())
  const visibleCount = table.getVisibleLeafColumns().length

  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <details className="relative">
          <summary className="flex h-8 cursor-pointer list-none items-center gap-1.5 rounded-md border border-border-strong px-2 text-sm hover:bg-surface-hover">
            <Columns3 className="size-4" aria-hidden="true" />
            Columns
          </summary>
          <div className="absolute right-0 z-10 mt-1 min-w-44 rounded-lg border border-border bg-popover p-2 shadow-overlay">
            {hideable.map((column) => (
              <label key={column.id} className="flex h-8 items-center gap-2 px-1 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={column.getIsVisible()}
                  onChange={column.getToggleVisibilityHandler()}
                />
                {typeof column.columnDef.header === 'string' ? column.columnDef.header : column.id}
              </label>
            ))}
          </div>
        </details>
      </div>

      <div className="overflow-x-auto rounded-lg border border-border">
        <table aria-label={label} aria-busy={isLoading || undefined} className="w-full border-collapse text-table">
          <thead className="sticky top-0 bg-surface">
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id} className="h-9 border-b border-border">
                {group.headers.map((header) => {
                  const sorted = header.column.getIsSorted()
                  const canSort = header.column.getCanSort()
                  const content = flexRender(header.column.columnDef.header, header.getContext())
                  return (
                    <th
                      key={header.id}
                      scope="col"
                      aria-sort={sorted === 'asc' ? 'ascending' : sorted === 'desc' ? 'descending' : canSort ? 'none' : undefined}
                      className="px-3 text-left text-micro font-medium uppercase tracking-[0.04em] text-muted-foreground"
                    >
                      {canSort ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="-mx-1 inline-flex items-center gap-1 rounded-sm px-1 uppercase hover:text-foreground"
                        >
                          {content}
                          {sorted === 'asc' ? (
                            <ArrowUp className="size-3" aria-hidden="true" />
                          ) : sorted === 'desc' ? (
                            <ArrowDown className="size-3" aria-hidden="true" />
                          ) : (
                            <ArrowUpDown className="size-3 opacity-50" aria-hidden="true" />
                          )}
                        </button>
                      ) : (
                        content
                      )}
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {isLoading
              ? Array.from({ length: skeletonRows }, (_, index) => (
                  <tr key={index} className={cn(ROW, 'border-b border-border last:border-b-0')} data-testid="skeleton-row">
                    <td colSpan={visibleCount} className="px-3">
                      <div className="h-3 animate-pulse rounded-sm bg-muted" />
                    </td>
                  </tr>
                ))
              : table.getRowModel().rows.map((row) => (
                  <tr
                    key={row.id}
                    tabIndex={onRowClick ? 0 : undefined}
                    onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                    onKeyDown={
                      onRowClick
                        ? (event) => {
                            if (event.key === 'Enter' && event.target === event.currentTarget) {
                              onRowClick(row.original)
                            }
                          }
                        : undefined
                    }
                    className={cn(
                      ROW,
                      'border-b border-border last:border-b-0 hover:bg-surface-hover',
                      onRowClick && 'cursor-pointer',
                    )}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className="px-3">
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
