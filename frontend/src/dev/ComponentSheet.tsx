import { Inbox, Plus } from "lucide-react";
import { type ReactNode, useState } from "react";

import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip as ChartHover, XAxis, YAxis } from "recharts";

import { ChartLegend } from "@/components/chart/ChartLegend";
import { ChartTooltip } from "@/components/chart/ChartTooltip";
import { areaProps, barProps, cursorProps, gridProps, xAxisProps, yAxisProps } from "@/components/chart/presets";
import { DateField } from "@/components/DateField";
import { colorsFor, SERIES } from "@/lib/chartTheme";
import { Alert } from "@/components/ui/alert";
import { Badge, StatusPill } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog, Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Checkbox, Input, Label, Select, Textarea } from "@/components/ui/form";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip } from "@/components/ui/tooltip";

// Every shared component and variant, for visual review in light and dark (?theme=dark).
// Fake values only.

const WORTH = ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"].map((month, i) => ({
  month,
  cash: 900 + i * 60,
  positions: 4000 + i * 500,
}));
const NAMES = { cash: "Liquidità", positions: "Investimenti" };
const WORTH_COLORS = colorsFor(["cash", "positions"]);

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold tracking-wide text-muted-foreground uppercase">{title}</h2>
      <div className="flex flex-wrap items-start gap-3">{children}</div>
    </section>
  );
}

export function ComponentSheet() {
  const [period, setPeriod] = useState<"month" | "year">("month");
  const [date, setDate] = useState("2026-10-27");
  const [confirm, setConfirm] = useState(false);
  const dark = document.documentElement.classList.contains("dark");
  return (
    <main className="mx-auto flex max-w-5xl flex-col gap-8 p-8">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Componenti</h1>
        <Button variant="secondary" asChild>
          <a href={dark ? "?" : "?theme=dark"}>{dark ? "Tema chiaro" : "Tema scuro"}</a>
        </Button>
      </div>

      <Section title="Button">
        <Button>
          <Plus size={16} aria-hidden="true" /> Aggiungi movimento
        </Button>
        <Button variant="secondary">Esporta</Button>
        <Button variant="ghost">Azzera filtri</Button>
        <Button variant="danger">Elimina</Button>
        <Button size="sm">Piccolo</Button>
        <Button disabled>Disattivo</Button>
      </Section>

      <Section title="Campi">
        <div className="flex w-56 flex-col gap-1.5">
          <Label htmlFor="s-note">Nota</Label>
          <Input id="s-note" placeholder="Coop" />
        </div>
        <div className="flex w-56 flex-col gap-1.5">
          <Label htmlFor="s-amount">Importo</Label>
          <Input id="s-amount" aria-invalid defaultValue="12,3,4" />
          <span className="text-xs text-danger">Importo non valido</span>
        </div>
        <div className="flex w-56 flex-col gap-1.5">
          <Label htmlFor="s-account">Conto</Label>
          <Select id="s-account" defaultValue="a">
            <option value="a">Banca Aurora</option>
            <option value="b">Contanti</option>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="s-date">Data</Label>
          <DateField id="s-date" value={date} onChange={(iso) => iso && setDate(iso)} />
        </div>
        <div className="flex w-72 flex-col gap-1.5">
          <Label htmlFor="s-msg">Messaggio</Label>
          <Textarea id="s-msg" defaultValue="spesa coop 32,40 carta" />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <Checkbox defaultChecked /> Mostra valore e P/L di P4
        </label>
      </Section>

      <Section title="Stati">
        <StatusPill tone="ok">In regola</StatusPill>
        <StatusPill tone="warning">Attenzione</StatusPill>
        <StatusPill tone="breach">Fuori regola</StatusPill>
        <StatusPill tone="info">Da controllare</StatusPill>
        <StatusPill tone="neutral">Non verificata</StatusPill>
        <Badge>escluso</Badge>
        <Badge tone="info">vacanza-lisbona-2026</Badge>
      </Section>

      <Section title="Avvisi">
        <Alert tone="danger" className="w-full">Il modello non risponde: riprova più tardi.</Alert>
        <Alert tone="warning" className="w-full">Prezzo non aggiornato da 9 giorni.</Alert>
        <Alert tone="success" className="w-full">Bozza approvata.</Alert>
        <Alert tone="info" className="w-full">Nessuna bozza da controllare.</Alert>
      </Section>

      <Section title="Card e tabella">
        <Card className="w-72">
          <CardHeader>
            <div>
              <CardTitle>P3 · Casa</CardTitle>
              <CardDescription>Obiettivo 22.000,00 €</CardDescription>
            </div>
            <StatusPill tone="ok">In linea</StatusPill>
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold tabular-nums">6.500,00 €</p>
          </CardContent>
          <CardFooter className="text-xs text-muted-foreground">Versamento mensile: 350,00 €</CardFooter>
        </Card>
        <Card className="min-w-96 flex-1">
          <Table>
            <THead>
              <TRow>
                <THeadCell>Data</THeadCell>
                <THeadCell>Conto</THeadCell>
                <THeadCell numeric>Importo</THeadCell>
              </TRow>
            </THead>
            <TBody>
              <TRow>
                <TCell>27/10/2026</TCell>
                <TCell>Banca Aurora</TCell>
                <TCell numeric className="text-success">+2.150,00 €</TCell>
              </TRow>
              <TRow>
                <TCell>25/10/2026</TCell>
                <TCell>Carta Nebbia</TCell>
                <TCell numeric className="text-danger">−18,00 €</TCell>
              </TRow>
            </TBody>
          </Table>
        </Card>
      </Section>

      <Section title="Scelte">
        <Segmented
          label="Periodo"
          value={period}
          onChange={setPeriod}
          options={[
            { value: "month", label: "Mese" },
            { value: "year", label: "Anno" },
          ]}
        />
        <Tabs defaultValue="rules" className="w-full">
          <TabsList aria-label="Sezioni">
            <TabsTrigger value="rules">Regole</TabsTrigger>
            <TabsTrigger value="planned">Spese pianificate</TabsTrigger>
          </TabsList>
          <TabsContent value="rules">Le regole del piano.</TabsContent>
          <TabsContent value="planned">Le spese pianificate.</TabsContent>
        </Tabs>
      </Section>

      <Section title="Finestre">
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="secondary">Apri una finestra</Button>
          </DialogTrigger>
          <DialogContent title="Nuovo movimento" description="Un movimento inserito a mano.">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="d-note">Nota</Label>
              <Input id="d-note" />
            </div>
            <DialogFooter>
              <Button variant="secondary">Annulla</Button>
              <Button>Salva</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
        <Button variant="danger" onClick={() => setConfirm(true)}>
          Chiedi conferma
        </Button>
        <ConfirmDialog
          open={confirm}
          onOpenChange={setConfirm}
          message="Eliminare questo movimento?"
          confirmLabel="Elimina"
          onConfirm={() => setConfirm(false)}
        />
        <Popover>
          <PopoverTrigger asChild>
            <Button variant="ghost">[1] corso.pdf, p. 12</Button>
          </PopoverTrigger>
          <PopoverContent aria-label="Passaggio">
            Il fondo di emergenza copre da tre a sei mesi di spese essenziali.
          </PopoverContent>
        </Popover>
        <Tooltip content="Confronta il saldo con l'estratto conto">
          <Button variant="secondary">Verifica saldo</Button>
        </Tooltip>
      </Section>

      <Section title="Grafici">
        <Card className="w-full">
          <CardHeader>
            <CardTitle>Come è cambiato il patrimonio?</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={WORTH}>
                  <CartesianGrid {...gridProps} />
                  <XAxis dataKey="month" {...xAxisProps} />
                  <YAxis {...yAxisProps} />
                  <ChartHover cursor={cursorProps} content={<ChartTooltip names={NAMES} />} />
                  {(["cash", "positions"] as const).map((key) => (
                    <Area key={key} type="monotone" dataKey={key} stackId="w" stroke={WORTH_COLORS[key]} fill={WORTH_COLORS[key]} {...areaProps} />
                  ))}
                </AreaChart>
              </ResponsiveContainer>
            </div>
            <ChartLegend
              items={(["cash", "positions"] as const).map((key) => ({ key, label: NAMES[key], color: WORTH_COLORS[key] ?? "" }))}
            />
          </CardContent>
        </Card>
        <Card className="w-full">
          <CardHeader>
            <CardTitle>I sei colori delle serie, in ordine</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-40 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={SERIES.map((color, i) => ({ slot: String(i + 1), value: 6 - i, color }))}>
                  <CartesianGrid {...gridProps} />
                  <XAxis dataKey="slot" {...xAxisProps} />
                  <YAxis {...yAxisProps} />
                  <Bar dataKey="value" {...barProps}>
                    {SERIES.map((color) => (
                      <Cell key={color} fill={color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </Section>

      <Section title="Vuoto e caricamento">
        <EmptyState
          className="w-full"
          icon={<Inbox aria-hidden="true" />}
          title="Nessuna bozza da controllare."
          action={<Button size="sm">Carica scontrino</Button>}
        >
          Le spese inviate su Telegram compaiono qui.
        </EmptyState>
        <div className="flex w-72 flex-col gap-2">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="h-8 w-56" />
          <Skeleton className="h-4 w-32" />
        </div>
      </Section>
    </main>
  );
}
