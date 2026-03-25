import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Box,
  Grid,
  Card,
  CardContent,
  Typography,
  Button,
  LinearProgress,
  Chip,
  Avatar,
  List,
  ListItem,
  ListItemAvatar,
  ListItemText,
} from '@mui/material';
import {
  VideoCall,
  Assignment,
  TrendingUp,
  EmojiEvents,
  Schedule,
  CheckCircle,
  AccessTime,
} from '@mui/icons-material';
import { Chart as ChartJS, ArcElement, Tooltip, Legend, CategoryScale, LinearScale, PointElement, LineElement } from 'chart.js';
import { Doughnut, Line } from 'react-chartjs-2';
import { useAuthStore } from '../../store/authStore';
import { slotAPI, candidatesAPI } from '../../services/api';

ChartJS.register(ArcElement, Tooltip, Legend, CategoryScale, LinearScale, PointElement, LineElement);

function CandidateDashboard() {
  const navigate = useNavigate();
  const { user } = useAuthStore();
  const [stats, setStats] = useState({
    completedInterviews: 0,
    pendingAssessments: 0,
    averageScore: 0,
    totalSessions: 0,
  });

  const [progress, setProgress] = useState({
    overall: 0,
    technical: 0,
    communication: 0
  });

  const [performanceData, setPerformanceData] = useState({
    labels: ['Week 1', 'Week 2', 'Week 3', 'Week 4'],
    datasets: [{
      label: 'Performance Score', data: [0, 0, 0, 0],
      borderColor: '#1976d2', backgroundColor: 'rgba(25, 118, 210, 0.1)',
      fill: true, tension: 0.4,
    }],
  });

  const [skillsData, setSkillsData] = useState({
    labels: ['Technical', 'Communication', 'Problem Solving', 'Behavioral'],
    datasets: [{ data: [0, 0, 0, 0], backgroundColor: ['#1976d2', '#42a5f5', '#90caf9', '#bbdefb'] }],
  });

  const [bookedInterviews, setBookedInterviews] = useState([]);

  useEffect(() => {
    if (user?.id) {
      fetchBookedInterviews();
      fetchActivities();
      fetchDashboardData();
    }
  }, [user?.id]);

  const fetchDashboardData = async () => {
    try {
      const resp = await candidatesAPI.getDashboardData(user.id);
      if (resp.data.stats) setStats(resp.data.stats);
      if (resp.data.progress) setProgress(resp.data.progress);
      if (resp.data.performanceData) setPerformanceData(resp.data.performanceData);
      if (resp.data.skillsData) setSkillsData(resp.data.skillsData);
    } catch (error) {
      console.error('Failed to fetch dashboard data:', error);
    }
  };


  const fetchBookedInterviews = async () => {
    try {
      const response = await slotAPI.getAll();
      const myInterviews = response.data.filter(
        slot => slot.status === 'booked' && slot.candidateId === user?.id
      );
      setBookedInterviews(myInterviews);
    } catch (error) {
      console.error('Failed to fetch booked interviews:', error);
    }
  };

  const [recentActivities, setRecentActivities] = useState([]);

  const fetchActivities = async () => {
    try {
      const resp = await candidatesAPI.getActivities(user.id);
      setRecentActivities(resp.data);
    } catch (error) {
      console.error('Failed to fetch activities:', error);
    }
  };

  const formatDate = (isoString) => {
    try {
      if (!isoString) return '';
      const d = new Date(isoString);
      return d.toLocaleString(undefined, {
        day: '2-digit', month: 'short', year: 'numeric',
        hour: '2-digit', minute: '2-digit'
      });
    } catch {
      return isoString;
    }
  };

  return (
    <Box>
      <Box sx={{ mb: 4 }}>
        <Typography variant="h4" fontWeight={600}>
          Welcome back, {user?.name || 'Candidate'}!
        </Typography>
        <Typography variant="body1" color="text.secondary">
          Track your interview progress and improve your skills
        </Typography>
      </Box>

      {/* Stats Cards */}
      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'primary.light', mr: 2 }}>
                  <VideoCall />
                </Avatar>
                <Typography variant="h4" fontWeight={600}>
                  {stats.completedInterviews}
                </Typography>
              </Box>
              <Typography variant="body2" color="text.secondary">
                Completed Interviews
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'warning.light', mr: 2 }}>
                  <Assignment />
                </Avatar>
                <Typography variant="h4" fontWeight={600}>
                  {stats.pendingAssessments}
                </Typography>
              </Box>
              <Typography variant="body2" color="text.secondary">
                Pending Assessments
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'success.light', mr: 2 }}>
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
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                <Avatar sx={{ bgcolor: 'secondary.light', mr: 2 }}>
                  <EmojiEvents />
                </Avatar>
                <Typography variant="h4" fontWeight={600}>
                  {stats.totalSessions}
                </Typography>
              </Box>
              <Typography variant="body2" color="text.secondary">
                Total Sessions
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* Quick Actions */}
      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Quick Actions
              </Typography>
              <Grid container spacing={2}>
                <Grid item xs={6}>
                  <Button
                    fullWidth
                    variant="contained"
                    startIcon={<VideoCall />}
                    onClick={() => navigate('/candidate/interview-selection')}
                    sx={{ py: 1.5 }}
                  >
                    Start Interview
                  </Button>
                </Grid>
                <Grid item xs={6}>
                  <Button
                    fullWidth
                    variant="outlined"
                    startIcon={<Assignment />}
                    onClick={() => navigate('/candidate/assessments')}
                    sx={{ py: 1.5 }}
                  >
                    Take Assessment
                  </Button>
                </Grid>
              </Grid>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Weekly Progress
              </Typography>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Typography variant="body2" sx={{ mr: 2, minWidth: 100 }}>
                  Overall Score
                </Typography>
                <LinearProgress
                  variant="determinate"
                  value={progress.overall}
                  sx={{ flexGrow: 1, height: 8, borderRadius: 4 }}
                />
                <Typography variant="body2" sx={{ ml: 2 }}>
                  {progress.overall}%
                </Typography>
              </Box>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Typography variant="body2" sx={{ mr: 2, minWidth: 100 }}>
                  Technical
                </Typography>
                <LinearProgress
                  variant="determinate"
                  value={progress.technical}
                  sx={{ flexGrow: 1, height: 8, borderRadius: 4 }}
                  color="success"
                />
                <Typography variant="body2" sx={{ ml: 2 }}>
                  {progress.technical}%
                </Typography>
              </Box>
              <Box sx={{ display: 'flex', alignItems: 'center' }}>
                <Typography variant="body2" sx={{ mr: 2, minWidth: 100 }}>
                  Communication
                </Typography>
                <LinearProgress
                  variant="determinate"
                  value={progress.communication}
                  sx={{ flexGrow: 1, height: 8, borderRadius: 4 }}
                  color="warning"
                />
                <Typography variant="body2" sx={{ ml: 2 }}>
                  {progress.communication}%
                </Typography>
              </Box>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* Charts and Activities */}
      <Grid container spacing={3}>
        <Grid item xs={12} md={8}>
          <Card>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Performance Trend
              </Typography>
              <Box sx={{ height: 300 }}>
                <Line
                  data={performanceData}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                      y: { beginAtZero: true, max: 100 },
                    },
                  }}
                />
              </Box>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} md={4}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Skill Distribution
              </Typography>
              <Box sx={{ height: 250 }}>
                <Doughnut
                  data={skillsData}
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
        <Grid item xs={12} md={6}>
          <Card>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Recent Activities
              </Typography>
              <List>
                {recentActivities.map((activity, index) => (
                  <ListItem key={activity.id || index} divider>
                    <ListItemAvatar>
                      <Avatar sx={{ bgcolor: activity.status === 'completed' ? 'success.light' : 'info.light' }}>
                        {activity.status === 'completed' ? <CheckCircle /> : <AccessTime />}
                      </Avatar>
                    </ListItemAvatar>
                    <ListItemText
                      primary={activity.title}
                      secondary={formatDate(activity.date)}
                    />
                    {(activity.score !== undefined && activity.score > 0) && (
                      <Chip
                        label={`${activity.score}%`}
                        color={activity.score >= 80 ? 'success' : activity.score >= 60 ? 'warning' : 'error'}
                        size="small"
                      />
                    )}
                    {activity.status === 'upcoming' && (
                      <Chip label="Upcoming" color="info" size="small" />
                    )}
                  </ListItem>
                ))}
              </List>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={6}>
          <Card>
            <CardContent>
              <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                Scheduled HR Interviews
              </Typography>
              {bookedInterviews.length === 0 ? (
                <Box sx={{ textAlign: 'center', py: 3 }}>
                  <Schedule sx={{ fontSize: 48, color: 'text.secondary', mb: 1 }} />
                  <Typography variant="body2" color="text.secondary">
                    No interviews scheduled yet
                  </Typography>
                  <Button
                    variant="outlined"
                    size="small"
                    onClick={() => navigate('/candidate/hr-interview-booking')}
                    sx={{ mt: 2 }}
                  >
                    Book Interview
                  </Button>
                </Box>
              ) : (
                <List>
                  {bookedInterviews.map((interview) => (
                    <ListItem key={interview.id} divider>
                      <ListItemAvatar>
                        <Avatar sx={{ bgcolor: 'primary.light' }}>
                          <VideoCall />
                        </Avatar>
                      </ListItemAvatar>
                      <ListItemText
                        primary={`Interview with ${interview.hrName || 'HR'}`}
                        secondary={`${interview.date} at ${interview.time} (${interview.duration} min)`}
                      />
                      {interview.videoCallLink && (
                        <Button
                          variant="contained"
                          size="small"
                          startIcon={<VideoCall />}
                          onClick={() => navigate(interview.videoCallLink)}
                          sx={{ ml: 1 }}
                        >
                          Join Call
                        </Button>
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

export default CandidateDashboard;
