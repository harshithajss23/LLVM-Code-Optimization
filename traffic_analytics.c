/*
 * Smart City Traffic Analytics Engine
 * Educational workload for an LLVM + MLIR optimization project.
 *
 * Input CSV columns:
 * sensor_id,timestamp,vehicle_count,avg_speed_kmh,occupancy_pct,road_capacity
 *
 * Build/run as a standalone C program:
 *   gcc -O0 -Wall -Wextra traffic_analytics.c -o traffic_analytics
 *   ./traffic_analytics traffic_data.csv report.csv
 *
 * Compare compiler output:
 *   clang -O0 -S -emit-llvm traffic_analytics.c -o traffic_O0.ll
 *   clang -O2 -S -emit-llvm traffic_analytics.c -o traffic_O2.ll
 *
 * This program is an example workload. It is not connected to live traffic feeds.
 */

#include <ctype.h>
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define LINE_BUFFER 1024
#define MAX_SENSORS 1000000

typedef struct {
    int sensor_id;
    long long timestamp;
    int vehicle_count;
    double avg_speed_kmh;
    double occupancy_pct;
    int road_capacity;
} TrafficRecord;

typedef struct {
    long long records_read;
    long long records_valid;
    long long records_invalid;
    long long total_vehicles;
    double total_speed;
    double total_occupancy;
    long long congestion_count;
    long long incident_count;
    double max_occupancy;
    double min_speed;
    double average_speed;
    double average_occupancy;
} TrafficSummary;

static void trim_newline(char *s) {
    size_t n;
    if (s == NULL) return;
    n = strlen(s);
    while (n > 0 && (s[n - 1] == '\n' || s[n - 1] == '\r')) {
        s[--n] = '\0';
    }
}

static int parse_integer(const char *text, long long *out) {
    char *end = NULL;
    long long value;
    if (text == NULL || *text == '\0') return 0;
    errno = 0;
    value = strtoll(text, &end, 10);
    if (errno != 0 || end == text || *end != '\0') return 0;
    *out = value;
    return 1;
}

static int parse_double_value(const char *text, double *out) {
    char *end = NULL;
    double value;
    if (text == NULL || *text == '\0') return 0;
    errno = 0;
    value = strtod(text, &end);
    if (errno != 0 || end == text || *end != '\0' || !isfinite(value)) return 0;
    *out = value;
    return 1;
}

static int parse_csv_record(char *line, TrafficRecord *record) {
    char *fields[6];
    char *cursor = line;
    int i;
    long long tmp;

    for (i = 0; i < 6; ++i) {
        fields[i] = cursor;
        if (i < 5) {
            char *comma = strchr(cursor, ',');
            if (comma == NULL) return 0;
            *comma = '\0';
            cursor = comma + 1;
        }
    }
    if (strchr(fields[5], ',') != NULL) return 0;

    if (!parse_integer(fields[0], &tmp) || tmp < 0 || tmp > 2147483647LL) return 0;
    record->sensor_id = (int)tmp;

    if (!parse_integer(fields[1], &record->timestamp) || record->timestamp < 0) return 0;
    if (!parse_integer(fields[2], &tmp) || tmp < 0 || tmp > 1000000LL) return 0;
    record->vehicle_count = (int)tmp;

    if (!parse_double_value(fields[3], &record->avg_speed_kmh) ||
        record->avg_speed_kmh < 0.0 || record->avg_speed_kmh > 250.0) return 0;

    if (!parse_double_value(fields[4], &record->occupancy_pct) ||
        record->occupancy_pct < 0.0 || record->occupancy_pct > 100.0) return 0;

    if (!parse_integer(fields[5], &tmp) || tmp < 1 || tmp > 1000000LL) return 0;
    record->road_capacity = (int)tmp;
    return 1;
}

static double clamp_double(double value, double low, double high) {
    if (value < low) return low;
    if (value > high) return high;
    return value;
}

/*
 * Simple rule-based congestion score.
 * Score range: 0..100. This is a demonstration heuristic, not a validated
 * traffic engineering model.
 */
static double calculate_congestion_score(const TrafficRecord *r) {
    double volume_ratio;
    double speed_penalty;
    double occupancy_score;
    double score;

    volume_ratio = (double)r->vehicle_count / (double)r->road_capacity;
    volume_ratio = clamp_double(volume_ratio, 0.0, 2.0);
    speed_penalty = (r->avg_speed_kmh >= 60.0)
        ? 0.0
        : ((60.0 - r->avg_speed_kmh) / 60.0) * 100.0;
    occupancy_score = r->occupancy_pct;

    score = 35.0 * (volume_ratio / 2.0 * 100.0) / 100.0
          + 35.0 * speed_penalty / 100.0
          + 30.0 * occupancy_score / 100.0;

    return clamp_double(score, 0.0, 100.0);
}

static const char *classify_congestion(double score) {
    if (score >= 75.0) return "SEVERE";
    if (score >= 50.0) return "HIGH";
    if (score >= 25.0) return "MODERATE";
    return "LOW";
}

/*
 * Incident heuristic flags unusual sensor combinations:
 * - very low speed with high occupancy, or
 * - vehicle count above 150% of reported road capacity.
 */
static int detect_possible_incident(const TrafficRecord *r) {
    int slow_and_crowded =
        (r->avg_speed_kmh < 8.0 && r->occupancy_pct >= 85.0);
    int overloaded =
        ((double)r->vehicle_count > 1.5 * (double)r->road_capacity);
    return slow_and_crowded || overloaded;
}

static void initialize_summary(TrafficSummary *s) {
    memset(s, 0, sizeof(*s));
    s->min_speed = 1.0e9;
    s->max_occupancy = 0.0;
}

static void update_summary(TrafficSummary *s, const TrafficRecord *r,
                           double score, int incident) {
    ++s->records_valid;
    s->total_vehicles += r->vehicle_count;
    s->total_speed += r->avg_speed_kmh;
    s->total_occupancy += r->occupancy_pct;

    if (score >= 50.0) ++s->congestion_count;
    if (incident) ++s->incident_count;
    if (r->occupancy_pct > s->max_occupancy) s->max_occupancy = r->occupancy_pct;
    if (r->avg_speed_kmh < s->min_speed) s->min_speed = r->avg_speed_kmh;
}

static void finalize_summary(TrafficSummary *s) {
    if (s->records_valid > 0) {
        s->average_speed = s->total_speed / (double)s->records_valid;
        s->average_occupancy = s->total_occupancy / (double)s->records_valid;
    } else {
        s->average_speed = 0.0;
        s->average_occupancy = 0.0;
        s->min_speed = 0.0;
    }
}

static int write_report_header(FILE *out) {
    return fprintf(out,
        "sensor_id,timestamp,vehicle_count,avg_speed_kmh,occupancy_pct,"
        "road_capacity,congestion_score,congestion_level,possible_incident\n") >= 0;
}

static int write_report_row(FILE *out, const TrafficRecord *r,
                            double score, const char *level, int incident) {
    return fprintf(out, "%d,%lld,%d,%.2f,%.2f,%d,%.2f,%s,%s\n",
        r->sensor_id, r->timestamp, r->vehicle_count,
        r->avg_speed_kmh, r->occupancy_pct, r->road_capacity,
        score, level, incident ? "YES" : "NO") >= 0;
}

static void print_summary(const TrafficSummary *s) {
    printf("\n=== SMART CITY TRAFFIC SUMMARY ===\n");
    printf("Records read          : %lld\n", s->records_read);
    printf("Valid records         : %lld\n", s->records_valid);
    printf("Invalid records       : %lld\n", s->records_invalid);
    printf("Total vehicles        : %lld\n", s->total_vehicles);
    printf("Average speed (km/h)  : %.2f\n", s->average_speed);
    printf("Average occupancy (%%) : %.2f\n", s->average_occupancy);
    printf("High/severe congestion: %lld\n", s->congestion_count);
    printf("Possible incidents    : %lld\n", s->incident_count);
    printf("Maximum occupancy (%%) : %.2f\n", s->max_occupancy);
    printf("Minimum speed (km/h)  : %.2f\n", s->min_speed);
}

int main(int argc, char **argv) {
    FILE *input;
    FILE *output;
    char line[LINE_BUFFER];
    TrafficRecord record;
    TrafficSummary summary;
    int first_line = 1;

    if (argc != 3) {
        fprintf(stderr, "Usage: %s input.csv output_report.csv\n", argv[0]);
        return EXIT_FAILURE;
    }

    input = fopen(argv[1], "r");
    if (input == NULL) {
        perror("Could not open input CSV");
        return EXIT_FAILURE;
    }

    output = fopen(argv[2], "w");
    if (output == NULL) {
        perror("Could not open output report");
        fclose(input);
        return EXIT_FAILURE;
    }

    initialize_summary(&summary);
    if (!write_report_header(output)) {
        fprintf(stderr, "Could not write report header.\n");
        fclose(input);
        fclose(output);
        return EXIT_FAILURE;
    }

    while (fgets(line, sizeof(line), input) != NULL) {
        double score;
        int incident;

        ++summary.records_read;
        trim_newline(line);

        if (first_line) {
            first_line = 0;
            if (strncmp(line, "sensor_id,", 10) == 0) continue;
        }

        if (!parse_csv_record(line, &record)) {
            ++summary.records_invalid;
            continue;
        }

        score = calculate_congestion_score(&record);
        incident = detect_possible_incident(&record);

        if (!write_report_row(output, &record, score,
                              classify_congestion(score), incident)) {
            fprintf(stderr, "Error writing output report.\n");
            fclose(input);
            fclose(output);
            return EXIT_FAILURE;
        }

        update_summary(&summary, &record, score, incident);
    }

    if (ferror(input)) {
        perror("Error reading input CSV");
        fclose(input);
        fclose(output);
        return EXIT_FAILURE;
    }

    finalize_summary(&summary);
    fclose(input);
    fclose(output);
    print_summary(&summary);

    return EXIT_SUCCESS;
}
