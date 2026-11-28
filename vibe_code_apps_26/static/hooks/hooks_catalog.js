/* NF-style plugin hooks — plain functions over Haystack/223P roles */
window.VIBE26_HOOKS = [
  {
    id: "economizer_permissive",
    title: "Economizer permissive",
    run(ctx) {
      const oat = ctx.read("outdoor_air_temp");
      const oaf = ctx.read("ahu_outdoor_air_flow");
      const ok = ctx.permissive("economizer") && (oat < ctx.read("return_air_temp") ? oaf > 0.15 : true);
      return { passed: ok, detail: `OAT=${oat?.toFixed(1)} OAflow=${oaf?.toFixed(3)}` };
    },
  },
  {
    id: "dat_tracking",
    title: "DAT tracking",
    run(ctx) {
      const dat = ctx.read("ahu_discharge_air_temp");
      const sp = ctx.read("ahu_discharge_air_temp_sp") || 12.8;
      const ok = Math.abs(dat - sp) <= 2.0;
      return { passed: ok, detail: `|DAT-SP|=${Math.abs(dat - sp).toFixed(2)} °C` };
    },
  },
  {
    id: "static_pressure_band",
    title: "Static pressure band",
    run(ctx) {
      const sap = ctx.read("ahu_static_pressure_sensed") ?? ctx.read("ahu_static_pressure");
      const ok = sap >= 400 && sap <= 1200;
      return { passed: ok, detail: `SAP=${sap?.toFixed(0)} Pa` };
    },
  },
  {
    id: "vav_minimum",
    title: "VAV minimum flow",
    run(ctx) {
      const f = ctx.read("vav_discharge_air_flow") || 0;
      const ok = f >= 0.12;
      return { passed: ok, detail: `VAV=${f.toFixed(3)} m³/s` };
    },
  },
];