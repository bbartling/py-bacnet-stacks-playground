/* NF-style plugin hooks — Open-FDD role ids (release/5.0.22) */
window.VIBE26_HOOKS = [
  {
    id: "economizer_permissive",
    title: "Economizer permissive",
    run(ctx) {
      const oat = ctx.read("outdoor_air_intake_temperature");
      const rat = ctx.read("return_air_temperature");
      const damper = ctx.read("outdoor_air_intake_damper_position");
      const ok = ctx.permissive("economizer") && (oat < rat ? damper > 10 : true);
      return { passed: ok, detail: `OAT=${oat?.toFixed(1)} RA=${rat?.toFixed(1)} OAD=${damper?.toFixed(0)}%` };
    },
  },
  {
    id: "dat_tracking",
    title: "DAT tracking",
    run(ctx) {
      const dat = ctx.read("discharge_air_temperature");
      const sp = ctx.read("discharge_air_temperature_setpoint") || 12.8;
      const ok = Math.abs(dat - sp) <= 2.0;
      return { passed: ok, detail: `|DAT-SP|=${Math.abs(dat - sp).toFixed(2)} °C` };
    },
  },
  {
    id: "static_pressure_band",
    title: "Static pressure band",
    run(ctx) {
      const sap = ctx.read("discharge_air_static_pressure_sensed") ?? ctx.read("discharge_air_static_pressure");
      const ok = sap >= 400 && sap <= 1200;
      return { passed: ok, detail: `SAP=${sap?.toFixed(0)} Pa` };
    },
  },
  {
    id: "vav_minimum",
    title: "VAV minimum flow",
    run(ctx) {
      const f = (ctx.read("discharge_air_volume_flow_rate@SPACE1-1") ?? ctx.read("discharge_air_volume_flow_rate")) || 0;
      const ok = f >= 0.12;
      return { passed: ok, detail: `VAV=${f.toFixed(3)} m³/s` };
    },
  },
];