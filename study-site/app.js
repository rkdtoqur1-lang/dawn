(() => {
  "use strict";

  // ---------------------------------------------------------------------------
  // 1. Cross-Section Region Data
  // ---------------------------------------------------------------------------
  const REGIONS = {
    source_metal: {
      badge: "전면 전극 & 오믹 접촉",
      title: "Source Metal & Ohmic Contact",
      role: "프로브 니들(Probe Needle)이 닿아 전류를 공급하고 N+ Source / P+ Body로 전류를 전달하는 전면 메탈층입니다.",
      process: "전면 메탈 증착(Al/Cu), Ni 실리사이드 오믹 접촉 어닐링, Passivation 오픈",
      params: [
        { label: "R_ds(on) ↑", cls: "up" },
        { label: "V_sd ↑", cls: "up" },
        { label: "V_th · BV_dss 정상", cls: "" }
      ],
      tip: "오믹 접촉 불량이나 Probe 니들 오염이 생기면 V_th·BV_dss는 정상인데 R_ds(on)과 V_sd만 동시에 올라갑니다. 팹 이슈로 넘기기 전 Probe 클리닝/크로스체크가 최우선입니다."
    },
    gate_oxide: {
      badge: "핵심 절연막 (SiC 난제)",
      title: "Gate Oxide (SiO₂) & SiC 계면",
      role: "게이트 전압(V_gs)을 채널에 전달하면서 게이트 누설(I_gss)을 막는 핵심 박막입니다. SiC에서는 계면 트랩(D_it) 제어가 수율과 신뢰성을 좌우합니다.",
      process: "열산화 또는 ALD/CVD 증착 산화막 + 고온 NO/N₂O 질화처리(NOA)",
      params: [
        { label: "V_th 변동/히스테리시스", cls: "warn" },
        { label: "I_gss ↑ / Gate Short", cls: "up" },
        { label: "R_ch (채널 이동도)", cls: "warn" }
      ],
      tip: "t_ox가 얇아지면 V_th↓와 R_ds(on)↓가 함께 움직이고 I_gss·Gate Screening 불량이 늘어납니다. NOA가 미흡해 D_it가 늘면 V_th↑와 R_ds(on)↑가 동반됩니다."
    },
    pwell: {
      badge: "채널 형성 영역",
      title: "P-well (P-Body) & 반전 채널",
      role: "V_gs > V_th일 때 표면에 전자 채널(Inversion Layer)을 형성해 전류가 흐르게 하며, OFF 시에는 드레인 고전압을 막는 PN 접합을 이룹니다.",
      process: "고에너지 Al 이온주입 + 1600~1800°C 고온 활성화 어닐링",
      params: [
        { label: "V_th 직접 결정", cls: "warn" },
        { label: "R_ch 변동", cls: "warn" },
        { label: "I_dss (Punch-through)", cls: "up" }
      ],
      tip: "P-well 도핑이 부족하면 V_th↓, R_ds(on)↓와 함께 드레인 공핍층이 소스까지 닿아 I_dss(Subthreshold 누설)가 증가합니다. t_ox 박막화와 구분하는 핵심 단서입니다."
    },
    jfet: {
      badge: "Planar 고유 저항 구간",
      title: "JFET 영역 (Planar MOSFET)",
      role: "양쪽 P-well 사이의 좁은 N- 통로입니다. OFF 시에는 게이트 산화막을 고전압으로부터 차폐하지만, ON 시에는 전류 병목(R_jfet)을 만듭니다.",
      process: "P-well 간격 리소그래피, JFET 도핑 이온주입",
      params: [
        { label: "R_ds(on) (R_jfet)", cls: "warn" },
        { label: "산화막 전계(신뢰성)", cls: "warn" }
      ],
      tip: "JFET 폭을 좁히면 게이트 산화막 보호엔 유리하지만 R_ds(on)이 올라가고, 넓히면 R_ds(on)은 낮아지지만 OFF 차단 시 게이트 산화막 전계가 높아집니다."
    },
    trench_corner: {
      badge: "Trench 핵심 취약부",
      title: "Trench 측벽 채널 & 바닥 P-Shield",
      role: "수직 측벽(a/m-face)을 채널로 써 이동도를 크게 높이는 대신, 트렌치 바닥 모서리에 전계가 집중되므로 하단에 깊은 P-shield를 두어 산화막을 보호합니다.",
      process: "SiC 트렌치 건식 식각, 바닥 P+ 이온주입(P-shield), Deposited Oxide(CVD/ALD)",
      params: [
        { label: "R_ch 대폭 감소", cls: "down" },
        { label: "I_gss / 산화막 파괴 위험", cls: "up" },
        { label: "BV_dss (P-shield 정렬)", cls: "warn" }
      ],
      tip: "트렌치 바닥 모서리는 열산화 시 두께가 얇아지기 쉽고 전계가 집중됩니다. Wafer 레벨 High-V_gs Gate Oxide Screening으로 외인성 취약 칩을 걸러내는 이유입니다."
    },
    drift_epi: {
      badge: "내압 결정층",
      title: "N- Drift Epitaxial Layer",
      role: "OFF 상태에서 650V~1700V+ 고전압을 견디는 공핍층이 형성되는 영역입니다. 두께(t_epi)와 도핑(N_d)이 BV_dss와 R_drift 트레이드오프를 결정합니다.",
      process: "4H-SiC CVD 에피택셜 성장, 결정 결함 제어(Triangle/Carrot/Micropipe/BPD)",
      params: [
        { label: "BV_dss 직접 결정", cls: "warn" },
        { label: "R_ds(on) (R_drift)", cls: "warn" },
        { label: "I_dss (에피 킬러 결함)", cls: "up" }
      ],
      tip: "BV_dss↓와 R_ds(on)↓가 같이 움직이면 Epi 도핑↑ 또는 두께↓를 최우선 의심합니다. 국부적 I_dss 폭증은 Triangle/Carrot 같은 에피 킬러 결함의 전형적 시그니처입니다."
    },
    substrate: {
      badge: "기판 & 후면 드레인",
      title: "N+ SiC Substrate & Backside Metal",
      role: "칩의 기계적 지지대이자 Chuck을 통해 Drain 전류가 빠져나가는 경로입니다. SiC 기판은 저항률이 Si보다 높아 얇게 가는 Backgrind 공정이 중요합니다.",
      process: "SiC 잉곳/웨이퍼, 후면 연삭(Backgrind), 레이저 어닐링 + Backside Metal",
      params: [
        { label: "R_ds(on) (R_sub + R_back)", cls: "up" },
        { label: "V_sd ↑", cls: "up" },
        { label: "Wafer Bow / Chuck 접촉", cls: "warn" }
      ],
      tip: "Backgrind 두께가 두껍거나 Backside 오믹이 나쁘면 R_ds(on)과 V_sd가 함께 상승합니다. 얇아진 웨이퍼는 휨(Bow) 때문에 Prober Chuck 진공·접촉 이슈도 함께 체크해야 합니다."
    }
  };

  let currentArch = "planar";
  let currentMode = "on";
  let selectedRegion = "gate_oxide";

  const svgHost = document.getElementById("svg-host");
  const diagramCaption = document.getElementById("diagram-caption");

  function renderCrossSection() {
    if (currentArch === "planar") {
      diagramCaption.textContent =
        currentMode === "on"
          ? "Planar (DMOS) · ON 상태: 전자가 N+ Source → 수평 P-well 채널 → 좁은 JFET 통로 → N- Drift → Drain으로 흐릅니다."
          : "Planar (DMOS) · OFF 차단 상태: N- Drift에 고전압 공핍층이 형성되며, 양쪽 P-well이 JFET 위 게이트 산화막을 전계로부터 보호합니다.";

      svgHost.innerHTML = `
        <svg viewBox="0 0 600 365" role="img" aria-label="Planar SiC MOSFET 단면도">
          <!-- Backside Metal & Substrate -->
          <g class="svg-region ${selectedRegion === "substrate" ? "selected" : ""}" data-region="substrate">
            <rect x="20" y="305" width="560" height="32" fill="#0284c7" stroke="#0369a1" stroke-width="1.5"/>
            <rect x="20" y="337" width="560" height="16" fill="#475569" stroke="#334155" stroke-width="1.5"/>
            <text x="300" y="325" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="700">N+ SiC Substrate (R_sub)</text>
            <text x="300" y="349" text-anchor="middle" fill="#f8fafc" font-size="10" font-weight="600">Backside Drain Metal (Chuck Contact)</text>
          </g>

          <!-- N- Drift Epi -->
          <g class="svg-region ${selectedRegion === "drift_epi" ? "selected" : ""}" data-region="drift_epi">
            <rect x="20" y="170" width="560" height="135" fill="#bae6fd" stroke="#38bdf8" stroke-width="1.5"/>
            <text x="300" y="258" text-anchor="middle" fill="#0c4a6e" font-size="14" font-weight="700">N- Drift Epitaxial Layer</text>
            <text x="300" y="278" text-anchor="middle" fill="#0369a1" font-size="11">BV_dss &amp; R_drift 결정 (두께 t_epi · 도핑 N_d)</text>
          </g>

          <!-- JFET Region -->
          <g class="svg-region ${selectedRegion === "jfet" ? "selected" : ""}" data-region="jfet">
            <rect x="235" y="96" width="130" height="82" fill="#7dd3fc" stroke="#0284c7" stroke-width="1.5" stroke-dasharray="4 3"/>
            <text x="300" y="138" text-anchor="middle" fill="#0c4a6e" font-size="12" font-weight="700">JFET 영역</text>
            <text x="300" y="154" text-anchor="middle" fill="#0369a1" font-size="10">(R_jfet 병목)</text>
          </g>

          <!-- Left & Right P-well -->
          <g class="svg-region ${selectedRegion === "pwell" ? "selected" : ""}" data-region="pwell">
            <path d="M20,96 L235,96 L235,165 Q235,180 218,180 L20,180 Z" fill="#c084fc" stroke="#9333ea" stroke-width="1.5"/>
            <path d="M365,96 L580,96 L580,180 L382,180 Q365,180 365,165 Z" fill="#c084fc" stroke="#9333ea" stroke-width="1.5"/>
            <text x="125" y="154" text-anchor="middle" fill="#3b0764" font-size="12" font-weight="700">P-well (Body)</text>
            <text x="475" y="154" text-anchor="middle" fill="#3b0764" font-size="12" font-weight="700">P-well (Body)</text>
            <!-- N+ Source pockets -->
            <rect x="115" y="96" width="76" height="30" rx="4" fill="#0284c7" stroke="#0369a1" stroke-width="1.2"/>
            <rect x="409" y="96" width="76" height="30" rx="4" fill="#0284c7" stroke="#0369a1" stroke-width="1.2"/>
            <text x="153" y="115" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">N+ Src</text>
            <text x="447" y="115" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">N+ Src</text>
            <!-- P+ Body Contact -->
            <rect x="45" y="96" width="66" height="30" rx="4" fill="#7e22ce"/>
            <rect x="489" y="96" width="66" height="30" rx="4" fill="#7e22ce"/>
            <text x="78" y="115" text-anchor="middle" fill="#ffffff" font-size="10" font-weight="700">P+ Cont</text>
            <text x="522" y="115" text-anchor="middle" fill="#ffffff" font-size="10" font-weight="700">P+ Cont</text>
            <!-- Horizontal Channel highlight -->
            <rect x="191" y="96" width="44" height="9" fill="#fef08a"/>
            <rect x="365" y="96" width="44" height="9" fill="#fef08a"/>
            <text x="213" y="120" text-anchor="middle" fill="#fef9c3" font-size="9.5" font-weight="700">수평채널</text>
            <text x="387" y="120" text-anchor="middle" fill="#fef9c3" font-size="9.5" font-weight="700">수평채널</text>
          </g>

          <!-- Gate Oxide & Poly Gate -->
          <g class="svg-region ${selectedRegion === "gate_oxide" ? "selected" : ""}" data-region="gate_oxide">
            <rect x="175" y="76" width="250" height="20" rx="3" fill="#fbbf24" stroke="#d97706" stroke-width="1.5"/>
            <rect x="195" y="42" width="210" height="34" rx="4" fill="#64748b" stroke="#334155" stroke-width="1.5"/>
            <text x="300" y="63" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="700">Poly-Si Gate</text>
            <text x="300" y="90" text-anchor="middle" fill="#78350f" font-size="10.5" font-weight="700">Gate Oxide (SiO₂) · D_it 계면</text>
          </g>

          <!-- Source Metal -->
          <g class="svg-region ${selectedRegion === "source_metal" ? "selected" : ""}" data-region="source_metal">
            <rect x="32" y="56" width="132" height="40" rx="5" fill="#94a3b8" stroke="#475569" stroke-width="1.5"/>
            <rect x="436" y="56" width="132" height="40" rx="5" fill="#94a3b8" stroke="#475569" stroke-width="1.5"/>
            <text x="98" y="80" text-anchor="middle" fill="#0f172a" font-size="11.5" font-weight="700">Source Metal</text>
            <text x="502" y="80" text-anchor="middle" fill="#0f172a" font-size="11.5" font-weight="700">Source Metal</text>
            <!-- Probe needle hint -->
            <polygon points="98,55 90,26 106,26" fill="#334155"/>
            <text x="98" y="20" text-anchor="middle" fill="#334155" font-size="10" font-weight="700">Probe Needle</text>
          </g>

          ${
            currentMode === "on"
              ? `
            <!-- ON-state Current Flow -->
            <g pointer-events="none">
              <path d="M153,102 L265,102 Q285,102 285,130 L285,305" fill="none" stroke="#16a34a" stroke-width="4" class="flow-path"/>
              <path d="M447,102 L335,102 Q315,102 315,130 L315,305" fill="none" stroke="#16a34a" stroke-width="4" class="flow-path"/>
              <polygon points="285,308 278,295 292,295" fill="#16a34a"/>
              <polygon points="315,308 308,295 322,295" fill="#16a34a"/>
              <rect x="218" y="196" width="164" height="24" rx="12" fill="#15803d"/>
              <text x="300" y="212" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">ON 전류 경로 (I_ds)</text>
            </g>
          `
              : `
            <!-- OFF-state Depletion & Field -->
            <g pointer-events="none">
              <path d="M20,188 Q235,205 300,192 Q365,205 580,188 L580,248 L20,248 Z" fill="rgba(239,68,68,0.16)" stroke="#ef4444" stroke-width="1.8" stroke-dasharray="5 4"/>
              <ellipse cx="300" cy="96" rx="46" ry="12" fill="rgba(245,158,11,0.38)" stroke="#d97706" stroke-width="2" class="pulse-hotspot"/>
              <rect x="190" y="206" width="220" height="26" rx="13" fill="#dc2626"/>
              <text x="300" y="223" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">OFF 공핍층 (고전압 차단 · BV_dss)</text>
              <text x="300" y="116" text-anchor="middle" fill="#b45309" font-size="10" font-weight="700">JFET 상단 산화막 전계 관리</text>
            </g>
          `
          }
        </svg>
      `;
    } else {
      diagramCaption.textContent =
        currentMode === "on"
          ? "Trench (UMOS) · ON 상태: JFET 영역이 없고 수직 측벽(a/m-face)을 따라 곧장 흘러 R_ch와 R_jfet이 크게 감소합니다."
          : "Trench (UMOS) · OFF 차단 상태: 트렌치 바닥 모서리에 강한 전계가 집중되므로 깊은 P-shield가 산화막을 차폐해야 합니다.";

      svgHost.innerHTML = `
        <svg viewBox="0 0 600 375" role="img" aria-label="Trench SiC MOSFET 단면도">
          <!-- Backside Metal & Substrate -->
          <g class="svg-region ${selectedRegion === "substrate" ? "selected" : ""}" data-region="substrate">
            <rect x="20" y="316" width="560" height="32" fill="#0284c7" stroke="#0369a1" stroke-width="1.5"/>
            <rect x="20" y="348" width="560" height="16" fill="#475569" stroke="#334155" stroke-width="1.5"/>
            <text x="300" y="336" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="700">N+ SiC Substrate (R_sub)</text>
            <text x="300" y="360" text-anchor="middle" fill="#f8fafc" font-size="10" font-weight="600">Backside Drain Metal (Chuck Contact)</text>
          </g>

          <!-- N- Drift Epi -->
          <g class="svg-region ${selectedRegion === "drift_epi" ? "selected" : ""}" data-region="drift_epi">
            <rect x="20" y="164" width="560" height="152" fill="#bae6fd" stroke="#38bdf8" stroke-width="1.5"/>
            <text x="300" y="286" text-anchor="middle" fill="#0c4a6e" font-size="13.5" font-weight="700">N- Drift Epitaxial Layer</text>
            <text x="300" y="304" text-anchor="middle" fill="#0369a1" font-size="11">JFET 영역 제거 → 셀 집적도 ↑, R_ds(on) ↓</text>
          </g>

          <!-- P-well Left & Right -->
          <g class="svg-region ${selectedRegion === "pwell" ? "selected" : ""}" data-region="pwell">
            <rect x="20" y="96" width="215" height="68" fill="#c084fc" stroke="#9333ea" stroke-width="1.5"/>
            <rect x="365" y="96" width="215" height="68" fill="#c084fc" stroke="#9333ea" stroke-width="1.5"/>
            <text x="94" y="147" text-anchor="middle" fill="#3b0764" font-size="11.5" font-weight="700">P-well (Body)</text>
            <text x="506" y="147" text-anchor="middle" fill="#3b0764" font-size="11.5" font-weight="700">P-well (Body)</text>
            <!-- N+ Source -->
            <rect x="165" y="96" width="70" height="28" fill="#0284c7" stroke="#0369a1" stroke-width="1.2"/>
            <rect x="365" y="96" width="70" height="28" fill="#0284c7" stroke="#0369a1" stroke-width="1.2"/>
            <text x="200" y="114" text-anchor="middle" fill="#ffffff" font-size="10.5" font-weight="700">N+ Src</text>
            <text x="400" y="114" text-anchor="middle" fill="#ffffff" font-size="10.5" font-weight="700">N+ Src</text>
            <!-- P+ Body Contact -->
            <rect x="70" y="96" width="80" height="28" fill="#7e22ce"/>
            <rect x="450" y="96" width="80" height="28" fill="#7e22ce"/>
            <text x="110" y="114" text-anchor="middle" fill="#ffffff" font-size="10" font-weight="700">P+ Cont</text>
            <text x="490" y="114" text-anchor="middle" fill="#ffffff" font-size="10" font-weight="700">P+ Cont</text>
            <!-- Vertical channels -->
            <rect x="225" y="124" width="10" height="40" fill="#fef08a"/>
            <rect x="365" y="124" width="10" height="40" fill="#fef08a"/>
            <text x="184" y="148" text-anchor="middle" fill="#581c87" font-size="10" font-weight="700">수직채널</text>
            <text x="416" y="148" text-anchor="middle" fill="#581c87" font-size="10" font-weight="700">수직채널</text>
          </g>

          <!-- Trench Gate Oxide & Poly Gate -->
          <g class="svg-region ${selectedRegion === "gate_oxide" ? "selected" : ""}" data-region="gate_oxide">
            <path d="M235,88 L365,88 L365,198 L235,198 Z" fill="#fbbf24" stroke="#d97706" stroke-width="1.5"/>
            <rect x="250" y="54" width="100" height="120" rx="4" fill="#64748b" stroke="#334155" stroke-width="1.5"/>
            <text x="300" y="108" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="700">Trench</text>
            <text x="300" y="125" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="700">Poly Gate</text>
            <text x="300" y="190" text-anchor="middle" fill="#78350f" font-size="10" font-weight="700">Gate Oxide (ALD/CVD)</text>
          </g>

          <!-- Deep P-Shield (clean non-overlapping clickable target) -->
          <g class="svg-region ${selectedRegion === "trench_corner" ? "selected" : ""}" data-region="trench_corner">
            <rect x="226" y="204" width="148" height="28" rx="10" fill="#9333ea" stroke="#581c87" stroke-width="1.5"/>
            <text x="300" y="222" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">Deep P-Shield (전계 차폐)</text>
          </g>

          <!-- Source Metal -->
          <g class="svg-region ${selectedRegion === "source_metal" ? "selected" : ""}" data-region="source_metal">
            <rect x="55" y="56" width="165" height="40" rx="5" fill="#94a3b8" stroke="#475569" stroke-width="1.5"/>
            <rect x="380" y="56" width="165" height="40" rx="5" fill="#94a3b8" stroke="#475569" stroke-width="1.5"/>
            <text x="137" y="80" text-anchor="middle" fill="#0f172a" font-size="11.5" font-weight="700">Source Metal</text>
            <text x="462" y="80" text-anchor="middle" fill="#0f172a" font-size="11.5" font-weight="700">Source Metal</text>
            <polygon points="137,55 129,26 145,26" fill="#334155"/>
            <text x="137" y="20" text-anchor="middle" fill="#334155" font-size="10" font-weight="700">Probe Needle</text>
          </g>

          ${
            currentMode === "on"
              ? `
            <g pointer-events="none">
              <path d="M225,112 L225,220 Q225,244 256,254 L256,314" fill="none" stroke="#16a34a" stroke-width="4" class="flow-path"/>
              <path d="M375,112 L375,220 Q375,244 344,254 L344,314" fill="none" stroke="#16a34a" stroke-width="4" class="flow-path"/>
              <polygon points="256,317 249,304 263,304" fill="#16a34a"/>
              <polygon points="344,317 337,304 351,304" fill="#16a34a"/>
              <rect x="44" y="232" width="160" height="24" rx="12" fill="#15803d"/>
              <text x="124" y="248" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">수직 직진 전류 (R_ch ↓)</text>
            </g>
          `
              : `
            <g pointer-events="none">
              <rect x="20" y="238" width="560" height="32" fill="rgba(239,68,68,0.14)" stroke="#ef4444" stroke-width="1.6" stroke-dasharray="5 4"/>
              <circle cx="240" cy="196" r="14" fill="rgba(239,68,68,0.38)" stroke="#dc2626" stroke-width="2" class="pulse-hotspot"/>
              <circle cx="360" cy="196" r="14" fill="rgba(239,68,68,0.38)" stroke="#dc2626" stroke-width="2" class="pulse-hotspot"/>
              <rect x="392" y="176" width="176" height="36" rx="8" fill="#dc2626"/>
              <text x="480" y="191" text-anchor="middle" fill="#ffffff" font-size="10.5" font-weight="700">트렌치 바닥 코너 전계 집중!</text>
              <text x="480" y="205" text-anchor="middle" fill="#fee2e2" font-size="9.5">P-shield 없이는 산화막 조기 파괴</text>
            </g>
          `
          }
        </svg>
      `;
    }

    // Bind SVG region click handlers
    svgHost.querySelectorAll(".svg-region").forEach((el) => {
      el.addEventListener("click", () => {
        const key = el.dataset.region;
        if (key && REGIONS[key]) {
          selectedRegion = key;
          renderCrossSection();
          renderInspector();
        }
      });
    });
  }

  function renderInspector() {
    const info = REGIONS[selectedRegion] || REGIONS.gate_oxide;
    document.getElementById("ins-badge").textContent = info.badge;
    document.getElementById("ins-title").textContent = info.title;
    document.getElementById("ins-role").textContent = info.role;
    document.getElementById("ins-process").textContent = info.process;
    document.getElementById("ins-tip").textContent = info.tip;

    const paramsHost = document.getElementById("ins-params");
    paramsHost.textContent = "";
    info.params.forEach((p) => {
      const chip = document.createElement("span");
      chip.className = `param-chip ${p.cls}`;
      chip.textContent = p.label;
      paramsHost.appendChild(chip);
    });
  }

  document.querySelectorAll("[data-arch]").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentArch = btn.dataset.arch;
      if (currentArch === "trench" && selectedRegion === "jfet") {
        selectedRegion = "trench_corner";
      } else if (currentArch === "planar" && selectedRegion === "trench_corner") {
        selectedRegion = "jfet";
      }
      document.querySelectorAll("[data-arch]").forEach((b) => {
        const active = b.dataset.arch === currentArch;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      renderCrossSection();
      renderInspector();
    });
  });

  document.querySelectorAll("[data-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentMode = btn.dataset.mode;
      document.querySelectorAll("[data-mode]").forEach((b) => {
        const active = b.dataset.mode === currentMode;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      renderCrossSection();
    });
  });

  // ---------------------------------------------------------------------------
  // 2. R_ds(on) Breakdown Visualizer
  // ---------------------------------------------------------------------------
  const RDSON_SCENARIOS = {
    planar1200: {
      showProbe: false,
      segments: [
        { name: "R_ch (채널)", pct: 34, color: "#7c3aed", desc: "(0001) 계면 트랩 영향으로 1200V Planar에서 가장 큰 비중 중 하나" },
        { name: "R_jfet", pct: 18, color: "#2563eb", desc: "P-well 사이 병목 저항 (내압 보호와 트레이드오프)" },
        { name: "R_drift (Epi)", pct: 28, color: "#0284c7", desc: "1200V 차단을 위한 N- Epi 드리프트층 저항" },
        { name: "R_sub/back", pct: 14, color: "#0f766e", desc: "N+ SiC 기판 두께 및 후면 메탈 저항" },
        { name: "R_contact", pct: 6, color: "#64748b", desc: "전면 Source 오믹 접촉 저항" }
      ],
      insight:
        "1200V Planar SiC에서는 R_ch + R_jfet 비중이 절반 이상을 차지합니다. 따라서 Gate Oxide(D_it), P-well, JFET 공정 산포가 R_ds(on) 분포에 매우 민감하게 나타납니다."
    },
    trench1200: {
      showProbe: false,
      segments: [
        { name: "R_ch (측벽)", pct: 18, color: "#7c3aed", desc: "a/m-face 높은 이동도 + 높은 셀 밀도로 R_ch 대폭 축소" },
        { name: "R_drift (Epi)", pct: 50, color: "#0284c7", desc: "채널·JFET이 줄어든 만큼 Epi 드리프트 비중이 상대적으로 증가" },
        { name: "R_sub/back", pct: 23, color: "#0f766e", desc: "전체 R_ds(on)이 낮아질수록 Backgrind 기판 박막화가 더욱 중요" },
        { name: "R_contact", pct: 9, color: "#64748b", desc: "전면 오믹 접촉 저항" }
      ],
      insight:
        "Trench 구조는 JFET 저항을 없애고 측벽 이동도를 높여 전체 R_ds(on)을 크게 줄입니다. 전체 저항이 작아진 만큼 기판 두께(Backgrind)와 Contact 저항 관리가 수율에 더 크게 작용합니다."
    },
    hv3300: {
      showProbe: false,
      segments: [
        { name: "R_ch (채널)", pct: 10, color: "#7c3aed", desc: "고내압에서는 채널 저항 비중이 크게 줄어듦" },
        { name: "R_jfet", pct: 8, color: "#2563eb", desc: "전체 대비 비중 감소" },
        { name: "R_drift (Epi)", pct: 72, color: "#0284c7", desc: "3300V+ 차단을 위해 두껍고 저도핑된 Epi가 지배적" },
        { name: "R_sub/back", pct: 7, color: "#0f766e", desc: "상대 비중 축소" },
        { name: "R_contact", pct: 3, color: "#64748b", desc: "상대 비중 축소" }
      ],
      insight:
        "3300V 이상 초고내압 소자에서는 N- Drift Epi가 R_ds(on)의 70% 이상을 지배합니다. 이 영역에서는 Epi 두께/도핑 균일도가 곧 R_ds(on)과 BV_dss의 핵심 변수입니다."
    },
    probeIssue: {
      showProbe: true,
      segments: [
        { name: "R_probe (접촉불량!)", pct: 36, color: "#dc2626", desc: "니들 오염·산화, Overdrive 부족, Kelvin 불량으로 얹힌 가짜 저항" },
        { name: "R_ch", pct: 22, color: "#7c3aed", desc: "실제 칩 내부 채널 저항은 정상" },
        { name: "R_jfet", pct: 12, color: "#2563eb", desc: "실제 칩 내부 정상" },
        { name: "R_drift", pct: 18, color: "#0284c7", desc: "실제 칩 내부 정상" },
        { name: "R_sub/cont", pct: 12, color: "#0f766e", desc: "실제 칩 내부 정상" }
      ],
      insight:
        "Wafer DC 실무 함정! 칩은 정상인데 Probe Card 접촉 저항이 얹히면 R_ds(on)과 V_sd가 동시에 튀어 대량 Overkill이 발생합니다. BV_dss·V_th가 정상이라면 니들 클리닝과 4-wire Kelvin 경로를 먼저 확인하세요."
    }
  };

  function renderRdson(key) {
    const data = RDSON_SCENARIOS[key];
    document.getElementById("probe-extra-formula").hidden = !data.showProbe;

    const barEl = document.getElementById("rdson-bar");
    const legendEl = document.getElementById("rdson-legend");
    barEl.textContent = "";
    legendEl.textContent = "";

    data.segments.forEach((seg) => {
      const div = document.createElement("div");
      div.className = "bar-seg";
      div.style.width = `${seg.pct}%`;
      div.style.backgroundColor = seg.color;
      div.textContent = seg.pct >= 12 ? `${seg.pct}%` : "";
      div.title = `${seg.name}: ${seg.pct}%`;
      barEl.appendChild(div);

      const card = document.createElement("div");
      card.className = "rdson-mini";
      card.style.borderTopColor = seg.color;

      const strong = document.createElement("strong");
      const nameSpan = document.createElement("span");
      nameSpan.style.color = "#0f172a";
      nameSpan.style.fontWeight = "700";
      nameSpan.textContent = seg.name;
      const pctSpan = document.createElement("span");
      pctSpan.style.color = seg.color;
      pctSpan.style.fontWeight = "800";
      pctSpan.textContent = `${seg.pct}%`;
      strong.append(nameSpan, pctSpan);

      const desc = document.createElement("span");
      desc.textContent = seg.desc;

      card.append(strong, desc);
      legendEl.appendChild(card);
    });

    document.getElementById("rdson-insight").textContent = data.insight;
  }

  document.querySelectorAll("[data-rdson]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-rdson]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderRdson(btn.dataset.rdson);
    });
  });

  // ---------------------------------------------------------------------------
  // 3. Wafer DC Fail Diagnostic Simulator
  // ---------------------------------------------------------------------------
  const SYMPTOMS = {
    epi: {
      patternName: "Center-to-Edge Gradient (Epi 도핑/두께 편차)",
      mapType: "gradient",
      badges: [
        { label: "BV_dss ↓", cls: "down" },
        { label: "R_ds(on) ↓", cls: "down" },
        { label: "V_th 정상", cls: "" }
      ],
      title: "N- Drift Epi 도핑 증가 또는 두께 감소 의심",
      summary:
        "내압(BV_dss)과 온저항(R_ds(on))이 같은 방향으로 동시에 내려갔고 V_th는 정상이라면, 채널/산화막이 아니라 드리프트층(Epi)의 도핑(N_d↑) 또는 두께(t_epi↓) 변동일 확률이 가장 높습니다.",
      causes: [
        "N- Epi 성장 공정에서 도핑 농도 상향 드리프트",
        "Epi 두께가 스펙 하한 쪽으로 얇게 성장됨",
        "웨이퍼 중심-가장자리 가스 유량 편차로 인한 Radial Gradient"
      ],
      actions: [
        "웨이퍼 맵에서 Center vs Edge의 BV_dss / R_ds(on) 산포 경향 확인",
        "Inline 계측 데이터(FTIR Epi 두께, Hg-CV 도핑 농도)와 Lot 매칭 비교",
        "반대 방향(BV_dss↑ + R_ds(on)↑) Lot과 경향 대조"
      ]
    },
    vth_low: {
      patternName: "Wafer-Wide Shift (Gate Oxide 또는 P-well 편차)",
      mapType: "shift_all",
      badges: [
        { label: "V_th ↓", cls: "down" },
        { label: "R_ds(on) ↓", cls: "down" },
        { label: "BV_dss 정상", cls: "" }
      ],
      title: "Gate Oxide(t_ox) 박막화 vs P-well 도핑 감소 구분 필요",
      summary:
        "채널을 켜기 쉬워지면서 V_th와 R_ds(on)이 같이 낮아졌습니다. 실무에서는 산화막 문제인지 P-well 이온주입 문제인지 추가 DC 지표로 바로 가르는 것이 핵심입니다.",
      causes: [
        "원인 A: Gate Oxide 두께(t_ox)가 목표보다 얇게 형성됨",
        "원인 B: P-well 이온주입 도핑 농도 감소 또는 활성화율 저하",
        "원인 C: 산화막 내 양전하(Fixed Oxide Charge) 증가"
      ],
      actions: [
        "I_gss 상승 · Gate Breakdown 저하 · C_iss 증가가 동반되면 → Gate Oxide(t_ox) 쪽",
        "I_gss는 정상인데 I_dss(Subthreshold/Punch-through)가 증가하면 → P-well 쪽",
        "Gate Oxide Screening 불량률 추이를 함께 확인"
      ]
    },
    contact: {
      patternName: "Site 편차 또는 Wafer 전체 R_ds(on) 상향",
      mapType: "site_stripe",
      badges: [
        { label: "R_ds(on) ↑", cls: "up" },
        { label: "V_sd ↑", cls: "up" },
        { label: "V_th · BV_dss 정상", cls: "" }
      ],
      title: "직렬 기생 저항 이슈 (Contact / Backgrind / Probe Card)",
      summary:
        "반도체 채널·접합 특성(V_th, BV_dss, I_dss)은 모두 정상인데 전류가 흐르는 경로의 전압 강하(R_ds(on), V_sd)만 높아졌습니다. 팹과 테스트 양쪽을 동시에 점검해야 합니다.",
      causes: [
        "전면 Ni 실리사이드 오믹 접촉(R_contact) 형성 불량",
        "Backgrind 두께 과다(R_sub↑) 또는 후면 메탈 접촉 저항 증가",
        "Probe Card 니들 오염·산화, Overdrive 부족, 4-wire Kelvin 센싱 불량"
      ],
      actions: [
        "Multi-site 테스트 시 특정 Site만 튀는지(Stripe 패턴) 즉시 확인",
        "니들 클리닝 후 동일 웨이퍼 재측정 또는 정상 Probe Card 크로스체크",
        "장비 무관하게 동일 웨이퍼에서 재현되면 Contact/Backgrind 팹 이력 조회"
      ]
    },
    idss_random: {
      patternName: "Random / Local Cluster Fail (Epi 킬러 결함)",
      mapType: "cluster",
      badges: [
        { label: "I_dss 급증", cls: "up" },
        { label: "BV_dss 조기 항복", cls: "up" },
        { label: "R_ds(on) · V_th 정상", cls: "" }
      ],
      title: "SiC Epi 결정 결함 (Triangle · Carrot · Micropipe)",
      summary:
        "SiC는 이상적 열 누설이 극도로 작습니다. 따라서 주변 칩은 정상인데 특정 칩들이 랜덤 또는 클러스터 형태로 I_dss 급증·조기 항복을 보인다면 결정 결함이 유력합니다.",
      causes: [
        "Epi 성장 중 발생한 Triangle, Carrot, Downfall 같은 킬러 결함",
        "기판에서 전파된 Micropipe 또는 국부 스크래치·파티클",
        "고전압 차단 시 결함 부위에서 국부 누설 경로 형성"
      ],
      actions: [
        "팹 광학 결함 검사(Candela / PL 맵)와 Wafer DC Fail 좌표 오버레이 비교",
        "클러스터 주변 정상 칩은 잠재 결함 위험 → GDBN(Good-Die-in-Bad-Neighborhood) 검토",
        "고전압 측정 시 Prober 척 절연 누설이 섞이지 않았는지 Open 체크 병행"
      ]
    },
    bv_ring: {
      patternName: "Edge / Ring Fail 패턴",
      mapType: "ring",
      badges: [
        { label: "BV_dss ↓ (외곽/링)", cls: "up" },
        { label: "I_dss 불안정", cls: "warn" },
        { label: "중심부 정상", cls: "" }
      ],
      title: "Edge Termination(JTE/FLR) 편차 또는 Passivation·Arcing",
      summary:
        "칩 외곽의 전계를 완화해 주는 Edge Termination 도핑이 최적 창(Dose Window)을 벗어나거나, 웨이퍼 외곽 Passivation 손상으로 고전압 Arcing이 발생할 때 나타납니다.",
      causes: [
        "JTE(Junction Termination Extension) / Guard Ring 도핑 농도 불균형",
        "웨이퍼 가장자리 Passivation 두께 불균일 · 크랙 · 오염",
        "Wafer Probe 고전압 인가 시 공기 중 표면 방전(Arcing)"
      ],
      actions: [
        "고전압 BV_dss 테스트 시 Fluorinert/질소 퍼지 등 절연 환경 및 프로브 팁 상태 점검",
        "Fail 칩의 현미경 검사로 외곽 Arcing(번마크) 흔적 여부 확인",
        "링 패턴이 Lot 반복이면 JTE 이온주입·식각 균일도 팹 피드백"
      ]
    },
    igss: {
      patternName: "Random Gate Fail + Screening 불량",
      mapType: "random_fail",
      badges: [
        { label: "I_gss ↑ / Short", cls: "up" },
        { label: "Gate Breakdown ↓", cls: "up" }
      ],
      title: "Gate Oxide 핀홀 · 외인성 결함 · 트렌치 코너 파괴",
      summary:
        "게이트 산화막의 국부 박막화, 표면 거칠기(Step bunching), 파티클, 또는 트렌치 바닥 모서리 전계 집중으로 인해 게이트 절연이 무너진 상태입니다.",
      causes: [
        "산화막 내 외인성 결함(핀홀, 파티클, 국부 얇은 영역)",
        "고온 활성화 어닐링 후 SiC 표면 Step bunching으로 인한 산화막 약화",
        "Trench 구조에서 바닥 코너 산화막 박막화 또는 P-shield 정렬 오차"
      ],
      actions: [
        "초기 저전압 I_gss Pass 칩 중 Gate Oxide Screening(High V_gs) 후 Fail 비율 추적",
        "ESD 손상(핸들링/프로버 정전기) 여부 확인을 위해 초기 vs 재측정 변화 관찰",
        "2강에서 다룰 Gate Oxide Screening 전압·시간 조건과 연계 분석"
      ]
    }
  };

  function drawWaferMap(mapType) {
    const svg = document.getElementById("wafer-map-svg");
    const cx = 110;
    const cy = 110;
    const radius = 94;
    const step = 15;
    let cells = "";

    // Wafer outline & notch
    cells += `<circle cx="${cx}" cy="${cy}" r="${radius + 4}" fill="#e2e8f0" stroke="#94a3b8" stroke-width="2"/>`;

    let rowIdx = 0;
    for (let y = cy - 82; y <= cy + 82; y += step) {
      let colIdx = 0;
      for (let x = cx - 82; x <= cx + 82; x += step) {
        const dx = x - cx;
        const dy = y - cy;
        const dist = Math.hypot(dx, dy);
        if (dist <= radius - 8) {
          let fill = "#10b981"; // pass

          if (mapType === "gradient") {
            if (dist > 64) fill = "#f59e0b";
            if (dist > 78) fill = "#ef4444";
          } else if (mapType === "shift_all") {
            fill = "#f59e0b";
            if ((rowIdx * 7 + colIdx * 13) % 19 === 0) fill = "#ef4444";
          } else if (mapType === "site_stripe") {
            if (colIdx % 4 === 1) fill = "#f59e0b";
            if (colIdx % 4 === 1 && rowIdx % 3 === 0) fill = "#ef4444";
          } else if (mapType === "cluster") {
            const cDist = Math.hypot(x - (cx + 28), y - (cy - 22));
            if (cDist < 24) fill = "#ef4444";
            else if (cDist < 34) fill = "#f59e0b";
            else if ((rowIdx * 11 + colIdx * 5) % 23 === 0) fill = "#ef4444";
          } else if (mapType === "ring") {
            if (dist > 66 && dist < 86) fill = "#ef4444";
            else if (dist >= 56 && dist <= 66) fill = "#f59e0b";
          } else if (mapType === "random_fail") {
            if ((rowIdx * 17 + colIdx * 31) % 11 === 0) fill = "#ef4444";
            else if ((rowIdx * 5 + colIdx * 13) % 17 === 0) fill = "#f59e0b";
          }

          cells += `<rect x="${x - 5.5}" y="${y - 5.5}" width="11" height="11" rx="2" fill="${fill}" stroke="#ffffff" stroke-width="1"/>`;
        }
        colIdx += 1;
      }
      rowIdx += 1;
    }

    // Bottom notch indicator
    cells += `<path d="M104,208 L110,201 L116,208 Z" fill="#64748b"/>`;
    svg.innerHTML = cells;
  }

  function renderSymptom(key) {
    const info = SYMPTOMS[key];
    document.getElementById("wf-pattern-name").textContent = info.patternName;
    drawWaferMap(info.mapType);

    const badgesHost = document.getElementById("diag-badges");
    badgesHost.textContent = "";
    info.badges.forEach((b) => {
      const span = document.createElement("span");
      span.className = `param-chip ${b.cls}`;
      span.textContent = b.label;
      badgesHost.appendChild(span);
    });

    document.getElementById("diag-title").textContent = info.title;
    document.getElementById("diag-summary").textContent = info.summary;

    const causesEl = document.getElementById("diag-causes");
    causesEl.textContent = "";
    info.causes.forEach((c) => {
      const li = document.createElement("li");
      li.textContent = c;
      causesEl.appendChild(li);
    });

    const actionsEl = document.getElementById("diag-actions");
    actionsEl.textContent = "";
    info.actions.forEach((a) => {
      const li = document.createElement("li");
      li.textContent = a;
      actionsEl.appendChild(li);
    });
  }

  document.querySelectorAll("[data-sym]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-sym]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderSymptom(btn.dataset.sym);
    });
  });

  // Initial renders (Lesson 01)
  renderCrossSection();
  renderInspector();
  renderRdson("planar1200");
  renderSymptom("epi");

  // ---------------------------------------------------------------------------
  // 4. Dynamic Lessons Loader (lessons.json -> 02강 이후 자동 렌더링)
  // ---------------------------------------------------------------------------
  /** @type {Map<number, object>} */
  const dynamicLessons = new Map();
  const lesson01View = document.getElementById("lesson-01-view");
  const dynamicLessonView = document.getElementById("dynamic-lesson-view");
  const lesson01Jumps = document.getElementById("lesson-01-jumps");
  const catalogStatusEl = document.getElementById("catalog-status");

  function setActiveSidebarButton(lessonNum) {
    document.querySelectorAll(".nav-item[data-lesson]").forEach((btn) => {
      const isCurrent = Number(btn.dataset.lesson) === lessonNum;
      btn.classList.toggle("active", isCurrent);
    });
  }

  function showLesson01() {
    setActiveSidebarButton(1);
    lesson01View.hidden = false;
    dynamicLessonView.hidden = true;
    if (lesson01Jumps) lesson01Jumps.hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function parseSafeSvg(svgMarkup) {
    const parser = new DOMParser();
    const doc = parser.parseFromString(svgMarkup, "image/svg+xml");
    const svgEl = doc.documentElement;
    if (!svgEl || svgEl.tagName.toLowerCase() !== "svg") {
      return null;
    }
    svgEl.querySelectorAll("script, foreignObject, iframe").forEach((el) => el.remove());
    svgEl.querySelectorAll("*").forEach((el) => {
      Array.from(el.attributes).forEach((attr) => {
        if (attr.name.toLowerCase().startsWith("on") || attr.value.toLowerCase().includes("javascript:")) {
          el.removeAttribute(attr.name);
        }
      });
    });
    return document.importNode(svgEl, true);
  }

  function renderDynamicLesson(lesson) {
    setActiveSidebarButton(lesson.lesson_number);
    lesson01View.hidden = true;
    dynamicLessonView.hidden = false;
    if (lesson01Jumps) lesson01Jumps.hidden = true;
    dynamicLessonView.textContent = "";

    // 1. Hero
    const hero = document.createElement("header");
    hero.className = "hero";

    const meta = document.createElement("div");
    meta.className = "hero-meta";
    const numPill = document.createElement("span");
    numPill.className = "pill pill-accent";
    numPill.textContent = `${String(lesson.lesson_number).padStart(2, "0")}강 · ${lesson.stage}`;
    meta.appendChild(numPill);

    const datePill = document.createElement("span");
    datePill.className = "pill";
    datePill.textContent = `발행일 ${lesson.published_date}`;
    meta.appendChild(datePill);

    (lesson.tags || []).forEach((tag) => {
      const t = document.createElement("span");
      t.className = "pill";
      t.textContent = tag;
      meta.appendChild(t);
    });

    const h2 = document.createElement("h2");
    h2.textContent = lesson.title;
    const desc = document.createElement("p");
    desc.className = "hero-desc";
    desc.textContent = lesson.summary;

    const metricsGrid = document.createElement("div");
    metricsGrid.className = "key-metrics";
    (lesson.key_metrics || []).forEach((m) => {
      const card = document.createElement("div");
      card.className = "metric-card";
      const lbl = document.createElement("span");
      lbl.className = "metric-label";
      lbl.textContent = m.label;
      const val = document.createElement("strong");
      val.className = "metric-value";
      val.textContent = m.value;
      const note = document.createElement("span");
      note.className = "metric-note";
      note.textContent = m.note;
      card.append(lbl, val, note);
      metricsGrid.appendChild(card);
    });

    hero.append(meta, h2, desc, metricsGrid);
    dynamicLessonView.appendChild(hero);

    // 2. Visual Diagram Card
    if (lesson.diagram) {
      const sec = document.createElement("section");
      sec.className = "card";
      const header = document.createElement("div");
      header.className = "card-header";
      const headerInner = document.createElement("div");
      const tag = document.createElement("span");
      tag.className = "section-tag";
      tag.textContent = "시각 도식";
      const title = document.createElement("h3");
      title.textContent = lesson.diagram.title;
      headerInner.append(tag, title);
      header.appendChild(headerInner);

      const box = document.createElement("div");
      box.className = "dynamic-svg-box";
      const cap = document.createElement("div");
      cap.className = "diagram-caption";
      cap.textContent = lesson.diagram.caption;
      box.appendChild(cap);

      const safeSvg = parseSafeSvg(lesson.diagram.svg_markup);
      if (safeSvg) {
        box.appendChild(safeSvg);
      }

      sec.append(header, box);
      dynamicLessonView.appendChild(sec);
    }

    // 3. Comparison Table Card
    if (lesson.comparison) {
      const sec = document.createElement("section");
      sec.className = "card";
      const header = document.createElement("div");
      header.className = "card-header";
      const headerInner = document.createElement("div");
      const tag = document.createElement("span");
      tag.className = "section-tag";
      tag.textContent = "핵심 비교표";
      const title = document.createElement("h3");
      title.textContent = lesson.comparison.title;
      headerInner.append(tag, title);
      header.appendChild(headerInner);

      const scroll = document.createElement("div");
      scroll.className = "table-scroll";
      const table = document.createElement("table");
      table.className = "compare-table";

      const thead = document.createElement("thead");
      const headRow = document.createElement("tr");
      ["비교 항목", lesson.comparison.left_header, lesson.comparison.right_header, "Wafer / ATE 테스트 시사점"].forEach(
        (text) => {
          const th = document.createElement("th");
          th.textContent = text;
          headRow.appendChild(th);
        }
      );
      thead.appendChild(headRow);

      const tbody = document.createElement("tbody");
      (lesson.comparison.rows || []).forEach((row) => {
        const tr = document.createElement("tr");
        [row.category, row.left_detail, row.right_detail, row.test_impact].forEach((val, idx) => {
          const td = document.createElement("td");
          td.textContent = val;
          if (idx === 3) td.className = "test-impact-cell";
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      });

      table.append(thead, tbody);
      scroll.appendChild(table);
      sec.append(header, scroll);
      dynamicLessonView.appendChild(sec);
    }

    // 4. Diagnostic Cases
    if (lesson.diagnostic_cases && lesson.diagnostic_cases.length > 0) {
      const sec = document.createElement("section");
      sec.className = "card";
      const header = document.createElement("div");
      header.className = "card-header";
      const headerInner = document.createElement("div");
      const tag = document.createElement("span");
      tag.className = "section-tag";
      tag.textContent = "실무 트러블슈팅";
      const title = document.createElement("h3");
      title.textContent = "현장 증상별 원인 추론 & 대응 체크리스트";
      headerInner.append(tag, title);
      header.appendChild(headerInner);

      const grid = document.createElement("div");
      grid.className = "diag-case-list";
      lesson.diagnostic_cases.forEach((item) => {
        const card = document.createElement("div");
        card.className = "diag-case-card";
        const h4 = document.createElement("h4");
        h4.textContent = `증상: ${item.symptom}`;
        const cause = document.createElement("p");
        cause.textContent = `의심 팹/소자 원인: ${item.suspected_fab_cause}`;
        const act = document.createElement("p");
        act.textContent = `Test Engineer 대응: ${item.test_engineer_action}`;
        card.append(h4, cause, act);
        grid.appendChild(card);
      });

      sec.append(header, grid);
      dynamicLessonView.appendChild(sec);
    }

    // 5. Interactive Quiz
    if (lesson.quiz && lesson.quiz.length > 0) {
      const sec = document.createElement("section");
      sec.className = "card";
      const header = document.createElement("div");
      header.className = "card-header";
      const headerInner = document.createElement("div");
      const tag = document.createElement("span");
      tag.className = "section-tag";
      tag.textContent = "실무 복습 퀴즈";
      const title = document.createElement("h3");
      title.textContent = "오늘의 핵심 이해도 체크";
      headerInner.append(tag, title);
      header.appendChild(headerInner);

      const list = document.createElement("div");
      list.className = "quiz-list";

      lesson.quiz.forEach((qItem, qIdx) => {
        const card = document.createElement("div");
        card.className = "quiz-card";
        const qText = document.createElement("p");
        qText.className = "quiz-q";
        qText.textContent = `Q${qIdx + 1}. ${qItem.question}`;

        const opts = document.createElement("div");
        opts.className = "quiz-options";
        const feedback = document.createElement("div");
        feedback.className = "quiz-feedback";
        feedback.hidden = true;

        qItem.options.forEach((optText, oIdx) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "quiz-opt-btn";
          btn.textContent = `${oIdx + 1}) ${optText}`;
          btn.addEventListener("click", () => {
            opts.querySelectorAll(".quiz-opt-btn").forEach((b, i) => {
              b.disabled = true;
              if (i === qItem.answer_index) b.classList.add("correct");
              else if (i === oIdx) b.classList.add("wrong");
            });
            const isCorrect = oIdx === qItem.answer_index;
            feedback.textContent = `${isCorrect ? "정답입니다! " : "아쉽습니다. "}${qItem.explanation}`;
            feedback.hidden = false;
          });
          opts.appendChild(btn);
        });

        card.append(qText, opts, feedback);
        list.appendChild(card);
      });

      sec.append(header, list);
      dynamicLessonView.appendChild(sec);
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function registerSidebarLessons(catalog) {
    const lessons = Array.isArray(catalog.lessons) ? catalog.lessons : [];
    const extraGroup = document.getElementById("extra-lessons-group");
    const extraList = document.getElementById("extra-lessons-list");

    lessons.forEach((lesson) => {
      dynamicLessons.set(lesson.lesson_number, lesson);
      const existingBtn = document.querySelector(`.nav-item[data-lesson="${lesson.lesson_number}"]`);
      if (existingBtn) {
        existingBtn.classList.remove("upcoming");
        existingBtn.disabled = false;
        const tag = existingBtn.querySelector(".soon-tag");
        if (tag) {
          tag.className = "new-tag";
          tag.textContent = "열람";
        }
        existingBtn.addEventListener("click", () => renderDynamicLesson(lesson));
      } else if (extraGroup && extraList) {
        extraGroup.hidden = false;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "nav-item";
        btn.dataset.lesson = String(lesson.lesson_number);

        const num = document.createElement("span");
        num.className = "nav-num";
        num.textContent = String(lesson.lesson_number).padStart(2, "0");

        const txt = document.createElement("span");
        txt.className = "nav-text";
        txt.textContent = lesson.title;

        const tag = document.createElement("span");
        tag.className = "new-tag";
        tag.textContent = "열람";

        btn.append(num, txt, tag);
        btn.addEventListener("click", () => renderDynamicLesson(lesson));
        extraList.appendChild(btn);
      }
    });

    if (catalogStatusEl && lessons.length > 0) {
      catalogStatusEl.textContent = `총 ${lessons.length + 1}개 강좌 열람 가능 (최근 갱신: ${lessons[lessons.length - 1].published_date})`;
    }

    // 이메일 링크(?lesson=N)로 접속한 경우 해당 강좌를 즉시 열어준다.
    const requestedLesson = Number(new URLSearchParams(window.location.search).get("lesson"));
    if (requestedLesson && dynamicLessons.has(requestedLesson)) {
      renderDynamicLesson(dynamicLessons.get(requestedLesson));
    }
  }

  const lesson01Btn = document.querySelector('.nav-item[data-lesson="1"]');
  if (lesson01Btn) {
    lesson01Btn.addEventListener("click", showLesson01);
  }

  fetch("lessons.json", { cache: "no-store" })
    .then((res) => (res.ok ? res.json() : null))
    .then((catalog) => {
      if (catalog) registerSidebarLessons(catalog);
    })
    .catch(() => {
      // file:// 직접 열기 등 fetch 불가 환경에서도 1강은 오류 없이 동작
    });
})();
