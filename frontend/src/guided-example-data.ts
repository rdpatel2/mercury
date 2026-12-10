// Fixed cases from PairDemoProvider (AAA, BBB), using the pair screen defaults.
// Prior cases completed before the featured signal. All prices, including SPY, are synthetic.
export const guidedExample = {
  "id": "pair-demo-v1-2023-11-17",
  "stock": "BBB",
  "peer": "AAA",
  "horizon": 5,
  "round_trip_cost": 0.002,
  "cases": [
    {
      "signal": "2021-07-30",
      "entry": "2021-08-02",
      "exit": "2021-08-09",
      "net_return": -0.033287,
      "peer_return": -0.030903,
      "spy_return": -0.005751,
      "spread_narrowed": true
    },
    {
      "signal": "2022-02-25",
      "entry": "2022-02-28",
      "exit": "2022-03-07",
      "net_return": -0.031463,
      "peer_return": -0.031778,
      "spy_return": -0.012349,
      "spread_narrowed": true
    },
    {
      "signal": "2022-09-14",
      "entry": "2022-09-15",
      "exit": "2022-09-22",
      "net_return": 0.027486,
      "peer_return": 0.025246,
      "spy_return": 0.007239,
      "spread_narrowed": true
    },
    {
      "signal": "2022-09-23",
      "entry": "2022-09-26",
      "exit": "2022-10-03",
      "net_return": 0.047314,
      "peer_return": 0.048699,
      "spy_return": 0.05721,
      "spread_narrowed": false
    },
    {
      "signal": "2023-04-21",
      "entry": "2023-04-24",
      "exit": "2023-05-01",
      "net_return": 0.021957,
      "peer_return": 0.02155,
      "spy_return": 0.010428,
      "spread_narrowed": true
    }
  ],
  "featured": {
    "signal": "2023-11-17",
    "entry": "2023-11-20",
    "exit": "2023-11-28",
    "net_return": 0.04856,
    "peer_return": 0.050151,
    "spy_return": 0.040741,
    "spread_narrowed": false
  },
  "days": [
    "2023-11-03",
    "2023-11-06",
    "2023-11-07",
    "2023-11-08",
    "2023-11-09",
    "2023-11-10",
    "2023-11-13",
    "2023-11-14",
    "2023-11-15",
    "2023-11-16",
    "2023-11-17"
  ],
  "stock_levels": [
    100.0,
    101.99,
    102.13,
    100.22,
    102.03,
    100.81,
    102.7,
    104.7,
    100.88,
    98.2,
    94.6
  ],
  "peer_levels": [
    100.0,
    101.91,
    101.98,
    100.02,
    101.76,
    100.71,
    102.77,
    104.38,
    100.76,
    98.22,
    99.08
  ],
  "stock_move": -0.036658,
  "peer_move": 0.00875
};
