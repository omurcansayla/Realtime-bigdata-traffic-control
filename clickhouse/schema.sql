CREATE TABLE IF NOT EXISTS traffic_metrics (
run_id String, scenario String, algorithm String, seed UInt32, window_end UInt32,
junction String, queue Float64, main_queue Float64, side_queue Float64, wait Float64,
speed Float64, occupancy Float64, vehicles UInt32, samples UInt32, plan UInt8,
emitted_at_ms UInt64, processed_at_ms UInt64, records_per_second Float64
) ENGINE=ReplacingMergeTree ORDER BY (run_id, window_end, junction);
CREATE TABLE IF NOT EXISTS control_events (
run_id String, scenario String, algorithm String, seed UInt32, window_end UInt32,
junction String, previous_plan UInt8, selected_plan UInt8, emitted_at_ms UInt64,
decided_at_ms UInt64, received_at_ms UInt64, latency_ms UInt64
) ENGINE=ReplacingMergeTree ORDER BY (run_id, window_end, junction);
CREATE TABLE IF NOT EXISTS run_summaries (
run_id String, scenario String, algorithm String, seed UInt32, arrived UInt32,
departed UInt32, unfinished UInt32, scheduled UInt32, undeparted UInt32, wait Float64, travel_time Float64, stops Float64,
time_loss Float64, speed Float64, throughput Float64, teleports UInt32, queue Float64,
co2_kg Float64
) ENGINE=ReplacingMergeTree ORDER BY run_id;

CREATE TABLE IF NOT EXISTS plan_applications (
run_id String, scenario String, algorithm String, seed UInt32, window_end UInt32,
junction String, selected_plan UInt8, emitted_at_ms UInt64, applied_at_ms UInt64,
applied_sim_time UInt32, application_latency_ms UInt64
) ENGINE=ReplacingMergeTree ORDER BY (run_id, window_end, junction);
