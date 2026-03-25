import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Box,
  Grid,
  Card,
  CardContent,
  Typography,
  Button,
  Chip,
  Alert,
  CircularProgress,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Avatar,
  Tabs,
  Tab,
} from '@mui/material';
import {
  CalendarMonth,
  AccessTime,
  Person,
  Check,
  EventAvailable,
  Cancel,
} from '@mui/icons-material';
import { slotAPI } from '../../services/api';
import { useAuthStore } from '../../store/authStore';

function HRInterviewBooking() {
  const navigate = useNavigate();
  const { user } = useAuthStore();
  const [slots, setSlots] = useState([]);
  const [myBookings, setMyBookings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedSlot, setSelectedSlot] = useState(null);
  const [confirmDialogOpen, setConfirmDialogOpen] = useState(false);
  const [cancelDialogOpen, setCancelDialogOpen] = useState(false);
  const [booking, setBooking] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [booked, setBooked] = useState(false);
  const [bookingResponse, setBookingResponse] = useState(null);
  const [error, setError] = useState('');
  const [tabValue, setTabValue] = useState(0);

  useEffect(() => {
    fetchData();
  }, []);

  const fetchData = async () => {
    try {
      setLoading(true);
      const response = await slotAPI.getAvailableSlots();
      setSlots(response.data);

      // Get user's bookings
      const allSlotsResponse = await slotAPI.getAll();
      const allSlots = allSlotsResponse.data || [];
      const userBookings = allSlots.filter(
        s => s.candidateId === user?.id || s.candidate === user?.name
      );
      setMyBookings(userBookings);
    } catch (err) {
      setError('Failed to load data');
    } finally {
      setLoading(false);
    }
  };

  const handleSlotSelect = (slot) => {
    if (slot.available) {
      setSelectedSlot(slot);
      setConfirmDialogOpen(true);
    }
  };

  const handleConfirmBooking = async () => {
    setBooking(true);
    setError('');

    try {
      const response = await slotAPI.bookSlot(selectedSlot.id, user?.id, user?.name, user?.email);
      setBookingResponse(response.data);
      setBooked(true);
      setConfirmDialogOpen(false);
      fetchData();
    } catch (err) {
      setError('Failed to book slot. Please try again.');
    } finally {
      setBooking(false);
    }
  };

  const handleCancelBooking = async () => {
    setCancelling(true);
    setError('');

    try {
      await slotAPI.cancelBooking(selectedSlot.id, user?.id, user?.name, user?.email);
      setCancelDialogOpen(false);
      setSelectedSlot(null);
      fetchData();
      setError('');
    } catch (err) {
      setError('Failed to cancel booking. Please try again.');
    } finally {
      setCancelling(false);
    }
  };

  const openCancelDialog = (slot) => {
    setSelectedSlot(slot);
    setCancelDialogOpen(true);
  };

  const groupSlotsByDate = () => {
    const grouped = {};
    slots.forEach(slot => {
      if (!grouped[slot.date]) {
        grouped[slot.date] = [];
      }
      grouped[slot.date].push(slot);
    });
    return grouped;
  };

  const formatDate = (dateStr) => {
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-US', {
      weekday: 'long',
      month: 'short',
      day: 'numeric',
    });
  };

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh' }}>
        <CircularProgress />
      </Box>
    );
  }

  if (booked) {
    return (
      <Box sx={{ textAlign: 'center', py: 8 }}>
        <EventAvailable sx={{ fontSize: 100, color: 'success.main', mb: 2 }} />
        <Typography variant="h4" fontWeight={600} sx={{ mb: 2 }}>
          Interview Booked Successfully!
        </Typography>
        <Typography variant="body1" color="text.secondary" sx={{ mb: 3 }}>
          Your interview has been scheduled for {formatDate(selectedSlot.date)} at {selectedSlot.time}
        </Typography>

        {bookingResponse?.emailSent && (
          <Alert severity="success" sx={{ maxWidth: 500, mx: 'auto', mb: 3 }}>
            Confirmation email with meeting link has been sent to your email.
          </Alert>
        )}

        {bookingResponse?.videoCallLink && (
          <Card sx={{ maxWidth: 600, mx: 'auto', mb: 3, p: 2 }}>
            <Typography variant="h6" sx={{ mb: 2 }}>
              Video Call Link
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
              Join the interview using this link at the scheduled time:
            </Typography>
            <Button
              variant="contained"
              color="primary"
              fullWidth
              href={bookingResponse.videoCallLink}
              target="_blank"
              sx={{ mb: 1 }}
            >
              Join Video Call
            </Button>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', wordBreak: 'break-all' }}>
              {bookingResponse.videoCallLink}
            </Typography>
          </Card>
        )}

        <Button variant="outlined" onClick={() => navigate('/candidate/dashboard')}>
          Back to Dashboard
        </Button>
      </Box>
    );
  }

  const groupedSlots = groupSlotsByDate();

  return (
    <Box>
      <Box sx={{ mb: 4 }}>
        <Typography variant="h4" fontWeight={600}>
          HR Interview Booking
        </Typography>
        <Typography variant="body1" color="text.secondary">
          Book or manage your interview slots
        </Typography>
      </Box>

      <Tabs value={tabValue} onChange={(e, v) => setTabValue(v)} sx={{ mb: 3 }}>
        <Tab label={`Available Slots (${slots.filter(s => s.available).length})`} />
        <Tab label={`My Bookings (${myBookings.length})`} />
      </Tabs>

      {error && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {error}
        </Alert>
      )}

      {tabValue === 0 && (
        <>
          {Object.keys(groupedSlots).length === 0 ? (
            <Alert severity="info">
              No available slots at the moment. Please check back later.
            </Alert>
          ) : (
            Object.entries(groupedSlots).map(([date, dateSlots]) => (
              <Box key={date} sx={{ mb: 4 }}>
                <Typography variant="h6" fontWeight={600} sx={{ mb: 2 }}>
                  <CalendarMonth sx={{ mr: 1, verticalAlign: 'middle' }} />
                  {formatDate(date)}
                </Typography>
                <Grid container spacing={2}>
                  {dateSlots.map((slot) => (
                    <Grid item xs={12} sm={6} md={4} key={slot.id}>
                      <Card
                        sx={{
                          cursor: slot.available ? 'pointer' : 'default',
                          opacity: slot.available ? 1 : 0.5,
                          transition: 'all 0.2s',
                          '&:hover': slot.available ? {
                            transform: 'translateY(-2px)',
                            boxShadow: 3,
                          } : {},
                        }}
                        onClick={() => handleSlotSelect(slot)}
                      >
                        <CardContent>
                          <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                            <Avatar sx={{ bgcolor: slot.available ? 'primary.main' : 'grey.400', mr: 2 }}>
                              <AccessTime />
                            </Avatar>
                            <Box>
                              <Typography variant="h6" fontWeight={600}>
                                {slot.time}
                              </Typography>
                              <Typography variant="body2" color="text.secondary">
                                <Person sx={{ fontSize: 14, mr: 0.5, verticalAlign: 'middle' }} />
                                {slot.hrName}
                              </Typography>
                            </Box>
                          </Box>
                          <Chip
                            label={slot.available ? 'Available' : 'Booked'}
                            color={slot.available ? 'success' : 'default'}
                            size="small"
                          />
                        </CardContent>
                      </Card>
                    </Grid>
                  ))}
                </Grid>
              </Box>
            ))
          )}
        </>
      )}

      {tabValue === 1 && (
        <>
          {myBookings.length === 0 ? (
            <Alert severity="info">
              You haven't booked any interview slots yet. Book a slot from the Available Slots tab.
            </Alert>
          ) : (
            <Grid container spacing={2}>
              {myBookings.map((booking) => (
                <Grid item xs={12} md={6} key={booking.id}>
                  <Card>
                    <CardContent>
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', mb: 2 }}>
                        <Box>
                          <Typography variant="h6" fontWeight={600}>
                            {formatDate(booking.date)}
                          </Typography>
                          <Typography variant="body1" color="text.secondary">
                            {booking.time} ({booking.duration} minutes)
                          </Typography>
                          <Typography variant="body2" sx={{ mt: 1 }}>
                            <Person sx={{ fontSize: 16, mr: 0.5, verticalAlign: 'middle' }} />
                            Interviewer: {booking.hrName}
                          </Typography>
                        </Box>
                        <Chip
                          label={booking.status}
                          color={booking.status === 'booked' ? 'success' : 'warning'}
                          size="small"
                        />
                      </Box>

                      {booking.videoCallLink && (
                        <Button
                          variant="contained"
                          color="primary"
                          fullWidth
                          href={booking.videoCallLink}
                          target="_blank"
                          sx={{ mb: 2 }}
                        >
                          Join Video Call
                        </Button>
                      )}

                      <Button
                        variant="outlined"
                        color="error"
                        fullWidth
                        startIcon={<Cancel />}
                        onClick={() => openCancelDialog(booking)}
                      >
                        Cancel Booking
                      </Button>
                    </CardContent>
                  </Card>
                </Grid>
              ))}
            </Grid>
          )}
        </>
      )}

      {/* Booking Confirmation Dialog */}
      <Dialog open={confirmDialogOpen} onClose={() => setConfirmDialogOpen(false)}>
        <DialogTitle>
          <Typography variant="h6" fontWeight={600}>
            Confirm Booking
          </Typography>
        </DialogTitle>
        <DialogContent>
          {selectedSlot && (
            <Box sx={{ py: 2 }}>
              <Typography variant="body1" sx={{ mb: 2 }}>
                Are you sure you want to book this interview slot?
              </Typography>
              <Box sx={{ bgcolor: 'grey.100', p: 2, borderRadius: 1 }}>
                <Typography variant="body2">
                  <strong>Date:</strong> {formatDate(selectedSlot.date)}
                </Typography>
                <Typography variant="body2">
                  <strong>Time:</strong> {selectedSlot.time}
                </Typography>
                <Typography variant="body2">
                  <strong>Interviewer:</strong> {selectedSlot.hrName}
                </Typography>
              </Box>
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmDialogOpen(false)}>Cancel</Button>
          <Button
            variant="contained"
            onClick={handleConfirmBooking}
            disabled={booking}
            startIcon={booking ? <CircularProgress size={20} /> : <Check />}
          >
            {booking ? 'Booking...' : 'Confirm Booking'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Cancel Booking Dialog */}
      <Dialog open={cancelDialogOpen} onClose={() => setCancelDialogOpen(false)}>
        <DialogTitle>
          <Typography variant="h6" fontWeight={600}>
            Cancel Booking
          </Typography>
        </DialogTitle>
        <DialogContent>
          {selectedSlot && (
            <Box sx={{ py: 2 }}>
              <Typography variant="body1" sx={{ mb: 2 }}>
                Are you sure you want to cancel this booking? This action cannot be undone.
              </Typography>
              <Box sx={{ bgcolor: 'grey.100', p: 2, borderRadius: 1 }}>
                <Typography variant="body2">
                  <strong>Date:</strong> {formatDate(selectedSlot.date)}
                </Typography>
                <Typography variant="body2">
                  <strong>Time:</strong> {selectedSlot.time}
                </Typography>
                <Typography variant="body2">
                  <strong>Interviewer:</strong> {selectedSlot.hrName}
                </Typography>
              </Box>
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCancelDialogOpen(false)}>Keep Booking</Button>
          <Button
            variant="contained"
            color="error"
            onClick={handleCancelBooking}
            disabled={cancelling}
            startIcon={cancelling ? <CircularProgress size={20} /> : <Cancel />}
          >
            {cancelling ? 'Cancelling...' : 'Cancel Booking'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}

export default HRInterviewBooking;
