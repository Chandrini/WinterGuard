// One continuous temperature scale, used by the pipes, the cards and the legend.
export const TEMP_STOPS = [
  [-20, [52, 66, 214]], [-8, [47, 123, 255]], [0, [120, 214, 255]], [2, [118, 236, 214]],
  [9, [190, 224, 104]], [15, [244, 190, 66]], [22, [240, 118, 38]], [32, [226, 66, 62]],
];

export function tempRgb(t) {
  if (t <= TEMP_STOPS[0][0]) return TEMP_STOPS[0][1];
  for (let k = 1; k < TEMP_STOPS.length; k++) {
    const [hi, b] = TEMP_STOPS[k], [lo, a] = TEMP_STOPS[k - 1];
    if (t <= hi) return a.map((v, j) => Math.round(v + ((b[j] - v) * (t - lo)) / (hi - lo)));
  }
  return TEMP_STOPS.at(-1)[1];
}

export const tempColor = (t) => `rgb(${tempRgb(t).join(",")})`;

export const tempGradient = (temps) => `linear-gradient(90deg, ${temps.map(tempColor).join(", ")})`;
