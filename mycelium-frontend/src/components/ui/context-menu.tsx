"use client"

import * as React from "react"
import { ContextMenu as Primitive } from "@base-ui/react/context-menu"
import { Check, ChevronRight, type LucideIcon } from "lucide-react"

import { cn } from "@/lib/utils"
import { Kbd, KbdChord } from "@/components/ui/kbd"
import { Tooltip } from "@/components/ui/tooltip"

/**
 * The right-click menu, one look everywhere it appears. A menu only gathers
 * what a row can already do (its hover buttons, its `…` menu, its keys), so
 * right-clicking is a faster way to the same actions, never the only way.
 *
 * `ContextMenuTrigger` renders its child in place (`render`), so wrapping a row
 * adds no element and changes no layout.
 */
function ContextMenu({ ...props }: Primitive.Root.Props) {
  return <Primitive.Root data-slot="context-menu" {...props} />
}

/** Text selected inside `el`, which a right-click there means to copy. */
function selectionWithin(el: Element): boolean {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !selection.toString().trim()) return false
  return el.contains(selection.anchorNode) || el.contains(selection.focusNode)
}

function ContextMenuTrigger({
  children,
  ...props
}: Omit<Primitive.Trigger.Props, "render" | "children"> & { children: React.ReactElement }) {
  // Whether text was selected before this right-click began. On a Mac a
  // right-click on a word selects that word first, so a selection seen only
  // at `contextmenu` would hand every right-click on text to the browser.
  // `null` when no press came before the menu (the Menu key, Shift+F10): any
  // selection then was made on purpose.
  const selectedBefore = React.useRef<boolean | null>(null)
  return (
    <Primitive.Trigger
      data-slot="context-menu-trigger"
      render={children}
      onMouseDownCapture={(event) => {
        if (event.button === 2 || event.ctrlKey) selectedBefore.current = selectionWithin(event.currentTarget)
      }}
      // Text selected beforehand keeps the browser's own menu, so Copy is
      // where it always is; our menu is for the row, not for a selection in
      // it. A word the right-click itself selected is let go.
      onContextMenu={(event) => {
        const before = selectedBefore.current ?? true
        selectedBefore.current = null
        if (!selectionWithin(event.currentTarget)) return
        if (before) event.preventBaseUIHandler()
        else window.getSelection()?.removeAllRanges()
      }}
      {...props}
    />
  )
}

/** The menu's look, shared with the dropdown menu (`dropdown-menu.tsx`). */
export const popupClass =
  "z-50 min-w-52 origin-[var(--transform-origin)] rounded-lg border border-border bg-popover p-1 text-popover-foreground shadow-lg outline-none duration-100 data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95 data-closed:animate-out data-closed:fade-out-0 data-closed:zoom-out-95"

function ContextMenuContent({ className, ...props }: Primitive.Popup.Props) {
  return (
    <Primitive.Portal>
      <Primitive.Positioner className="z-50" sideOffset={2}>
        <Primitive.Popup data-slot="context-menu-content" className={cn(popupClass, className)} {...props} />
      </Primitive.Positioner>
    </Primitive.Portal>
  )
}

export const itemClass =
  "flex w-full cursor-default select-none items-center gap-2 rounded-md px-2 py-1.5 text-label text-text outline-none data-highlighted:bg-hairline data-disabled:pointer-events-none data-disabled:opacity-50"

interface ItemProps extends Omit<Primitive.Item.Props, "children"> {
  children: React.ReactNode
  icon?: LucideIcon
  /** A keymap action whose chord is shown on the right, when one is bound. */
  action?: string
  /** A literal key to show on the right, for keys a view handles itself. */
  keys?: string
  /** Red, for deleting or removing. */
  destructive?: boolean
  /** Said on hover, beside the item: why it's disabled, or what it leaves alone. */
  hint?: string | null
}

function ContextMenuItem({ hint, ...props }: ItemProps) {
  if (!hint) return <MenuItem {...props} />
  // A disabled item takes no pointer, so the tooltip sits on a wrapper.
  return (
    <Tooltip content={hint} side="right">
      <span className="block">
        <MenuItem {...props} />
      </span>
    </Tooltip>
  )
}

function MenuItem({ children, icon: Icon, action, keys, destructive, className, ...props }: Omit<ItemProps, "hint">) {
  return (
    <Primitive.Item
      data-slot="context-menu-item"
      className={cn(itemClass, destructive && "text-red data-highlighted:bg-red/10", className)}
      {...props}
    >
      {Icon ? <Icon className="size-3.5 shrink-0 text-muted-foreground" /> : <span className="w-3.5 shrink-0" />}
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {action && <KbdChord size="xs" tone="muted" action={action} />}
      {keys && <Kbd size="xs" tone="muted">{keys}</Kbd>}
    </Primitive.Item>
  )
}

function ContextMenuSeparator({ className, ...props }: React.ComponentProps<typeof Primitive.Separator>) {
  return <Primitive.Separator className={cn("my-1 h-px bg-border", className)} {...props} />
}

function ContextMenuLabel({ className, ...props }: Primitive.GroupLabel.Props) {
  return (
    <Primitive.GroupLabel className={cn("px-2 pb-1 pt-1.5 text-micro font-medium text-faint", className)} {...props} />
  )
}

function ContextMenuGroup(props: Primitive.Group.Props) {
  return <Primitive.Group {...props} />
}

function ContextMenuRadioGroup(props: Primitive.RadioGroup.Props) {
  return <Primitive.RadioGroup {...props} />
}

function ContextMenuRadioItem({ children, className, ...props }: Primitive.RadioItem.Props) {
  return (
    <Primitive.RadioItem className={cn(itemClass, className)} {...props}>
      <span className="grid w-3.5 shrink-0 place-items-center">
        <Primitive.RadioItemIndicator>
          <Check className="size-3.5 text-accent" />
        </Primitive.RadioItemIndicator>
      </span>
      <span className="min-w-0 flex-1 truncate">{children}</span>
    </Primitive.RadioItem>
  )
}

/** A nested menu: `label` opens `children` to the side. */
function ContextMenuSub({
  label,
  icon: Icon,
  children,
}: {
  label: React.ReactNode
  icon?: LucideIcon
  children: React.ReactNode
}) {
  return (
    <Primitive.SubmenuRoot>
      <Primitive.SubmenuTrigger className={cn(itemClass, "data-popup-open:bg-hairline")}>
        {Icon ? <Icon className="size-3.5 shrink-0 text-muted-foreground" /> : <span className="w-3.5 shrink-0" />}
        <span className="min-w-0 flex-1 truncate">{label}</span>
        <ChevronRight className="size-3.5 shrink-0 text-faint" />
      </Primitive.SubmenuTrigger>
      <Primitive.Portal>
        <Primitive.Positioner className="z-50" sideOffset={4} alignOffset={-4}>
          <Primitive.Popup className={popupClass}>{children}</Primitive.Popup>
        </Primitive.Positioner>
      </Primitive.Portal>
    </Primitive.SubmenuRoot>
  )
}

/**
 * A menu's items in the one order every menu keeps: what opens the thing (or
 * is its main action, like Reply), then what copies it, then what reaches its
 * file, then what changes it, then what deletes or removes it. A group with
 * nothing in it is left out, and a line separates the ones shown.
 *
 * `first` is the one exception, on purpose: an action people reach for on this
 * kind of thing before anything else, by habit from every other app. Today
 * that's only Copy image on an image (right-click, Copy). Don't move it back
 * into `copy`.
 */
function ContextMenuGroups({
  first,
  open,
  copy,
  file,
  change,
  remove,
}: {
  first?: React.ReactNode
  open?: React.ReactNode
  copy?: React.ReactNode
  file?: React.ReactNode
  change?: React.ReactNode
  remove?: React.ReactNode
}) {
  const shown = [first, open, copy, file, change, remove].filter(hasItems)
  return (
    <>
      {shown.map((group, i) => (
        <React.Fragment key={i}>
          {i > 0 && <ContextMenuSeparator />}
          {group}
        </React.Fragment>
      ))}
    </>
  )
}

/** Whether a group holds anything to draw: not empty, and not only `false` or `null`. */
function hasItems(node: React.ReactNode): boolean {
  if (node === null || node === undefined || typeof node === "boolean") return false
  if (Array.isArray(node)) return node.some(hasItems)
  if (React.isValidElement(node) && node.type === React.Fragment) {
    return hasItems((node.props as { children?: React.ReactNode }).children)
  }
  return true
}

export {
  ContextMenu,
  ContextMenuGroups,
  ContextMenuTrigger,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuLabel,
  ContextMenuGroup,
  ContextMenuRadioGroup,
  ContextMenuRadioItem,
  ContextMenuSub,
}
