# policies/arterial_rules.tl
# Twin 4-way bidirectional signalized arterial policy (int_1 <-> int_2)
RULE r1:  IF emergency_vehicle_near(int_1)
          THEN set_phase(int_1, EMERGENCY_GREEN)
RULE r2:  IF emergency_vehicle_near(int_2)
          THEN set_phase(int_2, EMERGENCY_GREEN)
RULE r3:  IF (waiting(lane_w_in_0) > 2 OR waiting(lane_mid_w_0) > 2) AND waiting(lane_n1_in_0) < 3
          THEN set_phase(int_1, EW_GREEN)
RULE r4:  IF (waiting(lane_n1_in_0) > 2 OR waiting(lane_s1_in_0) > 2) AND waiting(lane_w_in_0) < 3
          THEN set_phase(int_1, NS_GREEN)
RULE r5:  IF (waiting(lane_mid_e_0) > 2 OR waiting(lane_e_in_0) > 2) AND waiting(lane_n2_in_0) < 3
          THEN set_phase(int_2, EW_GREEN)
RULE r6:  IF (waiting(lane_n2_in_0) > 2 OR waiting(lane_s2_in_0) > 2) AND waiting(lane_mid_e_0) < 3
          THEN set_phase(int_2, NS_GREEN)
RULE r7:  IF vehicle_count(road_n1_in) == 0 AND vehicle_count(road_s1_in) == 0 AND waiting(lane_w_in_0) > 0
          THEN skip_phase(int_1)
RULE r8:  IF vehicle_count(road_n2_in) == 0 AND vehicle_count(road_s2_in) == 0 AND waiting(lane_mid_e_0) > 0
          THEN skip_phase(int_2)
RULE r9:  IF avg_speed(road_w_in) < 5 AND waiting(lane_w_in_0) > 1
          THEN extend_green(int_1, 6)
RULE r10: IF avg_speed(road_mid_e) < 5 AND waiting(lane_mid_e_0) > 1
          THEN extend_green(int_2, 6)
RULE r11: IF phase_time(int_1) > 22
          THEN next_phase(int_1)
RULE r12: IF phase_time(int_2) > 22
          THEN next_phase(int_2)
RULE r13: IF density(road_n1_in) > 0.25
          THEN reroute(road_n1_in, road_w_in)
RULE r14: IF time_of_day IN_RANGE(7, 9)
          THEN set_cycle(int_1, 60)
