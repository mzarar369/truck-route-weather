import { LEVEL_COLORS, driverText, fmtTime } from '../risk'
import type { Checkpoint } from '../types'

interface Props {
  checkpoints: Checkpoint[]
  onFocus: (cp: Checkpoint) => void
}

export default function CheckpointTable({ checkpoints, onFocus }: Props) {
  return (
    <div className="cp-table-wrap">
      <table className="cp-table">
        <thead>
          <tr>
            <th>Mile</th>
            <th>ETA</th>
            <th title="Sustained wind, mph">Wind</th>
            <th title="Rain + showers, in/hr">Rain</th>
            <th title="Snowfall, in/hr">Snow</th>
            <th>Risk</th>
          </tr>
        </thead>
        <tbody>
          {checkpoints.map((cp) => (
            <tr
              key={cp.index}
              onClick={() => onFocus(cp)}
              tabIndex={0}
              onKeyDown={(e) => e.key === 'Enter' && onFocus(cp)}
            >
              <td>{Math.round(cp.mile)}</td>
              <td>{fmtTime(cp.eta)}</td>
              <td className={cp.levels.wind ? 'hot' : ''}>{cp.wind_mph.toFixed(0)}</td>
              <td className={cp.levels.rain ? 'hot' : ''}>{cp.rain_in_hr.toFixed(2)}</td>
              <td className={cp.levels.snow ? 'hot' : ''}>{cp.snow_in_hr.toFixed(2)}</td>
              <td>
                <span className="pill" style={{ background: LEVEL_COLORS[cp.level] }}>
                  {cp.level_name}
                </span>
                <small> {driverText(cp)}</small>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
