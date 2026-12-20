# policies/rules.tl
RULE r1:  IF waiting(lane_N1) > 10 THEN set_phase(int_1, NS_GREEN)
RULE r2:  IF waiting(lane_E1) > 10 THEN set_phase(int_1, EW_GREEN)
RULE r3:  IF avg_speed(road_A) < 3 THEN extend_green(int_1, 10)
RULE r4:  IF vehicle_count(road_B) == 0 AND waiting(lane_E1) > 3
          THEN set_phase(int_2, EW_GREEN)
RULE r5:  IF waiting(lane_N1) > 20 AND waiting(lane_E1) < 5
          THEN set_phase(int_1, NS_GREEN)
RULE r6:  IF emergency_vehicle_near(int_1)
          THEN set_phase(int_1, EMERGENCY_GREEN)
RULE r7:  IF phase_time(int_1) > 60 THEN next_phase(int_1)
RULE r8:  IF waiting(lane_S2) > 15 OR waiting(lane_N2) > 15
          THEN set_phase(int_2, NS_GREEN)
RULE r9:  IF density(road_C) > 0.8 THEN reroute(road_C, road_D)
RULE r10: IF time_of_day IN_RANGE(7, 9) THEN set_cycle(int_1, 90)
