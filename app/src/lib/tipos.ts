/** Forma de los JSON que escriben `radar.exportar` y `radar.prevision`. */

export type Fila = Record<string, number | null>;

interface ModeloBase {
  variables: string[];
  /** Medio ancho del intervalo del 90 % para cada hora (0-23), en €/MWh. */
  q90_hora: number[];
  /** Si existe, el modelo predice la variación sobre esta columna (precio de hoy). */
  relativo_a?: string;
  respaldo_ref?: number;
}

export interface ModeloPersistencia extends ModeloBase {
  tipo: "persistencia";
  columna: string;
  respaldo: number;
}

export interface ModeloRidge extends ModeloBase {
  tipo: "ridge";
  numericas: string[];
  medianas: number[];
  medias: number[];
  escalas: number[];
  horas: number[];
  coef: number[];
  intercepto: number;
}

export interface Arbol {
  variable: number[];
  umbral: number[];
  nan_izq: number[];
  izq: number[];
  der: number[];
  valor: number[];
}

export interface ModeloBoosting extends ModeloBase {
  tipo: "gradient_boosting";
  inicial: number;
  arboles: Arbol[];
}

export type ModeloJson = ModeloPersistencia | ModeloRidge | ModeloBoosting;

export interface Metricas {
  mae: number;
  rmse: number;
  sesgo: number;
  mediana_error_abs: number;
  correlacion: number;
}

export interface DatosModelo {
  generado_en: string;
  elegido: string;
  nombres: Record<string, string>;
  etiquetas: Record<string, string>;
  modelo: ModeloJson;
  entrenado_hasta: string;
  metricas_test: Metricas & { cobertura_90: number; mejora_vs_hoy: number };
  candidatos_test: Record<string, Metricas>;
  cv_mae: Record<string, { mean: number; std: number }>;
  tamanos: { train: number; calibracion: number; test: number };
  periodos: Record<"train" | "calibracion" | "test", [string, string]>;
  importancias: { variable: string; etiqueta: string; aumento_mae: number }[];
  error_por_hora: { hora: number; error: number; error_hoy: number }[];
  error_por_mes: { mes: string; error: number; error_hoy: number; precio_medio: number }[];
}

export interface HoraPrevista {
  fecha: string;
  hora: number;
  prediccion: number;
  inferior: number;
  superior: number;
  precio_hoy: number | null;
}

export interface DatosPrevision {
  generado_en: string;
  fecha: string;
  horas: HoraPrevista[];
  resumen: {
    media: number;
    hora_min: number;
    hora_max: number;
    horas_cero: number;
    mejor_bloque?: { inicio: number; fin: number; precio: number };
    media_hoy?: number;
    cambio_vs_hoy?: number;
  };
  entradas: Fila[];
  seguimiento: {
    dias: number;
    mae: number | null;
    cobertura_90: number | null;
    por_dia: {
      fecha: string;
      mae: number;
      cobertura: number;
      precio_medio: number;
      prediccion_media: number;
    }[];
  };
}

export interface CifrasEstrategias {
  dias: number;
  horas_bloque: number;
  consumo_eur_mwh: Record<"fijo" | "hoy" | "radar" | "perfecta", number>;
  ahorro_anual_eur_por_mw: Record<"hoy" | "radar" | "perfecta", number>;
  captura_consumo: Record<"hoy" | "radar", number | null>;
  bateria_margen_eur: Record<"hoy" | "radar" | "perfecta", number>;
  captura_bateria: Record<"hoy" | "radar", number | null>;
  acierto_hora_bloque: number;
  acierto_hora_bloque_hoy: number;
}

export interface DatosMercado {
  generado_en: string;
  rango: { desde: string; hasta: string };
  por_anio: {
    anio: string;
    precio_medio: number;
    horas: number;
    horas_cero: number;
    horas_negativas: number;
    gas_medio: number;
    renovable_pct: number;
    spread_medio: number;
    pct_horas_cero: number;
  }[];
  mensual: {
    mes: string;
    precio_medio: number;
    gas_medio: number | null;
    horas_cero: number;
    renovable_pct: number | null;
    solar_gwh: number | null;
    eolica_gwh: number | null;
  }[];
  perfil_horario: { anio: string; estacion: string; hora: number; precio_medio: number }[];
  relaciones: Record<string, { gas: number; renovable: number; dias: number }>;
  precio_por_renovable: { renovable_pct: number; precio_medio: number; dias: number }[];
  dias_destacados: {
    mas_caro: { fecha: string; precio_medio: number };
    mas_barato: { fecha: string; precio_medio: number };
    mas_horas_cero: { fecha: string; horas_cero: number };
  };
  hora_mas_barata_primavera: number | null;
  estrategias: CifrasEstrategias;
}
