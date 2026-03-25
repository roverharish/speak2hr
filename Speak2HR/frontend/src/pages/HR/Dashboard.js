import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Box,
  Grid,
  Card,
  CardContent,
  Typography,
  Avatar,
  List,
  ListItem,
  ListItemAvatar,
  ListItemText,
  Chip,
  Button,
  CircularProgress,
  Alert,
} from '@mui/material';
import {
  People,
  EventAvailable,
  Assessment,
  TrendingUp,
  Schedule,
  VideoCall,
  Refresh,
} from '@mui/icons-material';
import { Chart as ChartJS, ArcElement, Tooltip, Legend, CategoryScale, LinearScale, BarElement } from 'chart.js';
import { Doughnut, Bar } from 'react-chartjs-2';
import { useAuthStore } from '../../store/authStore';
import { candidatesAPI, slotAPI, evaluationsAPI, adminAPI } from '../../services/api';

ChartJS.register(ArcElement, Tooltip, Legend, CategoryScale, LinearScale, BarElement);

function HRDashboard() {
  const navigate = useNavigate();
  const { user } = useAuthStore();
  const [loading, setLoading] = useState(true);
  const [stats, setStats] = useState({
    totalCandidates: 0,
    interviewsToday: 0,
    pendingEvaluations: 0,
    averageScore: 0,
  });
  const [recentCandidates, setRecentCandidates] = useState([]);
  const [upcomingInterviews, setUpcomingInterviews] = useState([]);
  const [weeklyReport, setWeeklyReport] = useState(null);
  const [allHrSlots, setAllHrSlots] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    fetchDashboardData();
  }, []);

  const fetchDashboardData = async () => {
    try {
      setLoading(true);
      setError('');

      // Fetch stats
      const statsResponse = await candidatesAPI.getStats();
      setStats(statsResponse.data);

      // Fetch candidates for recent list
      const candidatesResponse = await candidatesAPI.getAll();
      const candidates = candidatesResponse.data || [];
      setRecentCandidates(candidates.slice(0, 4));

      // Fetch slots for today's interviews - filter by logged-in HR
      const slotsResponse = await slotAPI.getAll();
      const slots = slotsResponse.data || [];
      const today = new Date().toISOString().split('T')[0];

      // Filter slots for this HR user
      const hrSlots = slots.filter(slot =>
        slot.hrEmail === user?.email ||
        slot.hrName === user?.name ||
        !slot.hrEmail ||
        slot.hrName === 'HR Manager'
      );

      setAllHrSlots(hrSlots);

      const todaySlots = hrSlots
        .filter(s => s.status === 'booked' && s.date === today)
        .slice(0, 5)
        .map(s => ({
          id: s.id,
          candidate: s.candidate || 'Unknown',
          time: s.time,
          date: s.date,
          role: 'Interview',
          videoCallLink: s.videoCallLink,
          candidateEmail: s.candidateEmail,
        }));
      setUpcomingInterviews(todaySlots);

      // Generate weekly report
      generateWeeklyReport(candidates, slots);

    } catch (err) {
      console.error('Failed to fetch dashboard data:', err);
      setError('Failed to load dashboard data');
    } finally {
      setLoading(false);
    }
  };

  const generateWeeklyReport = (candidates, slots) => {
    const today = new Date();
    const weekAgo = new Date(today);
    weekAgo.setDate(weekAgo.getDate() - 7);

    // Calculate weekly stats
    const weeklySlots = slots.filter(s => {
      const slotDate = new Date(s.date);
      return s.status === 'booked' && slotDate >= weekAgo && slotDate <= today;
    });

    const totalInterviews = weeklySlots.length;
    const completedInterviews = weeklySlots.filter(s => s.status === 'completed').length;
    const upcomingInterviews = weeklySlots.filter(s => s.status === 'booked').length;

    // Calculate average score from candidates
    const candidatesWithScores = candidates.filter(c => c.score > 0);
    const avgScore = candidatesWithScores.length > 0
      ? candidatesWithScores.reduce((sum, c) => sum + c.score, 0) / candidatesWithScores.length
      : 0;

    setWeeklyReport({
      totalInterviews,
      completedInterviews,
      upcomingInterviews,
      averageScore: avgScore.toFixed(1),
      newCandidates: candidates.length,
      period: `Last 7 days (${weekAgo.toLocaleDateString()} - ${today.toLocaleDateString()})`
    });
  };

  const initiateVideoCall = (videoCallLink) => {
    if (videoCallLink) {
      navigate(videoCallLink);
    }
  };

  const sendWeeklyReport = async () => {
    if (!weeklyReport) return;

    try {
      // In a real implementation, this would send the report via email
      console.log('Sending weekly report:', weeklyReport);
      alert(`Weekly Report for ${weeklyReport.period}\n\n` +
        `Total Interviews: ${weeklyReport.totalInterviews}\n` +
        `Completed: ${weeklyReport.completedInterviews}\n` +
        `Upcoming: ${weeklyReport.upcomingInterviews}\n` +
        `Average Score: ${weeklyReport.averageScore}%\n` +
        `New Candidates: ${weeklyReport.newCandidates}\n\n` +
        `Report would be sent to all candidates and HR.`);
    } catch (err) {
      console.error('Failed to send weekly report:', err);
      setError('Failed to send weekly report');
    }
  };

  // Calculate performance distribution from candidates
  const getPerformanceData = () => {
    const excellent = recentCandidates.filter(c => c.score >= 85).length;
    const good = recentCandidates.filter(c => c.score >= 70 && c.score < 85).length;
    const average = recentCandidates.filter(c => c.score >= 60 && c.score < 70).length;
    const poor = recentCandidates.filter(c => c.score < 60).length;

    return {
      labels: ['Excellent', 'Good', 'Average', 'Poor'],
      datasets: [
        {
          data: [excellent || 1, good || 1, average || 1, poor || 1],
          backgroundColor: ['#4caf50', '#2196f3', '#ff9800', '#f44336'],
        },
      ],
    };
  };

  // Calculate weekly dynamic data for chart
  const getWeeklyData = () => {
    // Generate dates for the last 7 days including today
    const labels = [];
    const data = [0, 0, 0, 0, 0, 0, 0];
    const today = new Date();

    // Start from 6 days ago moving forward to today
    for (let i = 6; i >= 0; i--) {
      const d = new Date(today);
      d.setDate(d.getDate() - i);
      labels.push(d.toLocaleDateString('en-US', { weekday: 'short' }));

      const dateString = d.toISOString().split('T')[0];

      // Count slots for this day for this HR explicitly
      const daySlots = allHrSlots.filter(s => s.date === dateString && s.status !== 'available');
      data[6 - i] = daySlots.length;
    }

    return {
      labels: labels,
      datasets: [
        {
          label: 'Interviews',
          data: data,
          backgroundColor: '#1976d2',
        },
      ],
    };
  };

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh' }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box>
      <Box sx={{ mb: 4, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Box>
          <Typography variant="h4" fontWeight={600}>
            HR Dashboard
          </Typography>
          <Typography variant="body1" color="text.secondary">
            Welcome back, {user?.name || 'HR Manager'}
          </Typography>
        </Box>
        <Button
          variant="outlined"
          startIcon={<Refresh />}
          onClick={fetchDashboardData}
        >
          Refresh
        </Button>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError('')}>
          {error}
        </Alert>
      )}

      {/* Stats Cards */}
      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'primary.light', mr: 2 }}>
                  <People />
                </Avatar>
                <Typography variant="h4" fontWeight={600}>
                  {stats.totalCandidates}
                </Typography>
              </Box>
              <Typography variant="body2" color="text.secondary">
                Total Candidates
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'success.light', mr: 2 }}>
                  <EventAvailable />
                </Avatar>
                <Typography variant="h4" fontWeight={600}>
                  {stats.interviewsToday}
                </Typography>
              </Box>
              <Typography variant="body2" color="text.secondary">
                Interviews Today
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'warning.light', mr: 2 }}>
                  <Assessment />
                </Avatar>
                <Typography variant="h4" fontWeight={600}>
                  {stats.pendingEvaluations}
                </Typography>
              </Box>
              <Typography variant="body2" color="text.secondary">
                Pending Evaluations
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'info.light', mr: 2 }}>
                  <TrendingUp />
                </Avatar>
                <Typography variant="h4" fontWeight={600}>
                  {stats.averageScore}%
                </Typography>
              </Box>
              <Typography variant="body2" color="text.secondary">
                Average Score
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* Charts and Lists */}
      <Grid container spacing={3}>
        {/* Weekly Interviews Chart */}
        <Grid item xs={12} md={8}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Weekly Interview Activity
              </Typography>
              <Box sx={{ height: 300 }}>
                <Bar
                  data={getWeeklyData()}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                      y: { beginAtZero: true },
                    },
                  }}
                />
              </Box>
            </CardContent>
          </Card>
        </Grid>

        {/* Performance Distribution */}
        <Grid item xs={12} md={4}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Performance Distribution
              </Typography>
              <Box sx={{ height: 250 }}>
                <Doughnut
                  data={getPerformanceData()}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                      legend: {
                        position: 'bottom',
                        labels: { boxWidth: 12 },
                      },
                    },
                  }}
                />
              </Box>
            </CardContent>
          </Card>
        </Grid>

        {/* Weekly Report Summary */}
        {weeklyReport && (
          <Grid item xs={12}>
            <Card>
              <CardContent>
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
                  <Typography variant="h6" fontWeight={600}>
                    Weekly Report Summary
                  </Typography>
                  <Button
                    variant="contained"
                    size="small"
                    onClick={sendWeeklyReport}
                  >
                    Send Report to All
                  </Button>
                </Box>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                  {weeklyReport.period}
                </Typography>
                <Grid container spacing={2}>
                  <Grid item xs={6} sm={3}>
                    <Typography variant="h5" fontWeight={600} color="primary">
                      {weeklyReport.totalInterviews}
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      Total Interviews
                    </Typography>
                  </Grid>
                  <Grid item xs={6} sm={3}>
                    <Typography variant="h5" fontWeight={600} color="success.main">
                      {weeklyReport.completedInterviews}
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      Completed
                    </Typography>
                  </Grid>
                  <Grid item xs={6} sm={3}>
                    <Typography variant="h5" fontWeight={600} color="warning.main">
                      {weeklyReport.upcomingInterviews}
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      Upcoming
                    </Typography>
                  </Grid>
                  <Grid item xs={6} sm={3}>
                    <Typography variant="h5" fontWeight={600} color="info.main">
                      {weeklyReport.averageScore}%
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      Average Score
                    </Typography>
                  </Grid>
                </Grid>
              </CardContent>
            </Card>
          </Grid>
        )}

        {/* Recent Candidates */}
        <Grid item xs={12} md={6}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
                <Typography variant="h6" fontWeight={600}>
                  Recent Candidates
                </Typography>
                <Button size="small" onClick={() => navigate('/hr/candidates')}>
                  View All
                </Button>
              </Box>
              {recentCandidates.length === 0 ? (
                <Typography color="text.secondary">No candidates yet</Typography>
              ) : (
                <List>
                  {recentCandidates.map((candidate) => (
                    <ListItem key={candidate.id} divider>
                      <ListItemAvatar>
                        <Avatar sx={{ bgcolor: 'primary.main' }}>
                          {candidate.name.charAt(0)}
                        </Avatar>
                      </ListItemAvatar>
                      <ListItemText
                        primary={candidate.name}
                        secondary={candidate.role}
                      />
                      <Box sx={{ textAlign: 'right' }}>
                        <Typography variant="body2" fontWeight={600}>
                          {candidate.score}%
                        </Typography>
                        <Chip
                          label={candidate.status}
                          size="small"
                          color={candidate.status === 'Passed' ? 'success' : 'warning'}
                        />
                      </Box>
                    </ListItem>
                  ))}
                </List>
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* Today's Interviews */}
        <Grid item xs={12} md={6}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
                <Typography variant="h6" fontWeight={600}>
                  Today's Interviews
                </Typography>
                <Button size="small" onClick={() => navigate('/hr/slots')}>
                  Manage Slots
                </Button>
              </Box>
              {upcomingInterviews.length === 0 ? (
                <Typography color="text.secondary">No interviews scheduled for today</Typography>
              ) : (
                <List>
                  {upcomingInterviews.map((interview) => (
                    <ListItem key={interview.id} divider>
                      <ListItemAvatar>
                        <Avatar sx={{ bgcolor: 'secondary.main' }}>
                          <Schedule />
                        </Avatar>
                      </ListItemAvatar>
                      <ListItemText
                        primary={interview.candidate}
                        secondary={`${interview.date} at ${interview.time}`}
                      />
                      {interview.videoCallLink ? (
                        <Button
                          variant="contained"
                          size="small"
                          startIcon={<VideoCall />}
                          onClick={() => initiateVideoCall(interview.videoCallLink)}
                          color="success"
                        >
                          Start Call
                        </Button>
                      ) : (
                        <Chip label="No Link" size="small" color="default" />
                      )}
                    </ListItem>
                  ))}
                </List>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
}

export default HRDashboard;
