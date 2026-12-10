/// <reference types="vite/client" />

declare module 'plotly.js-dist-min' {
  const Plotly: {
    react(element: HTMLElement, traces: unknown[], layout: object, config: object): Promise<unknown>;
    purge(element: HTMLElement): void;
  };
  export default Plotly;
}
